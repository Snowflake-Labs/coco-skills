"""Reference semantics for version-ordered incremental upserts."""

from collections import Counter


def normalize_row(row):
    if not isinstance(row, (list, tuple)) or len(row) != 3:
        raise ValueError("Expected key, version and payload")

    key, version, payload = row

    if not isinstance(key, str) or not key:
        raise ValueError("Business key must be a nonempty string")

    if type(version) is not int or version <= 0:
        raise ValueError("Source version must be a positive integer")

    if type(payload) is not int:
        raise ValueError("Payload must be an integer")

    return key, version, payload


def index_target(rows):
    target = {}

    for raw_row in rows:
        row = normalize_row(raw_row)
        key = row[0]

        if key in target:
            raise ValueError(f"Duplicate target key: {key}")

        target[key] = row

    return target


def apply_batch(target, batch):
    """Apply a batch atomically, or reject conflicting events."""

    events = {}

    for raw_row in batch:
        row = normalize_row(raw_row)
        key, version, payload = row
        identity = (key, version)

        # Identical events may repeat. Conflicting payloads may not.
        if identity in events and events[identity] != row:
            return "CONFLICT", target.copy()

        events[identity] = row

        # Reject conflicts at the currently stored version.
        existing = target.get(key)

        if (
            existing is not None
            and existing[1] == version
            and existing != row
        ):
            return "CONFLICT", target.copy()

    # Validation is complete before changing any target values.
    result = target.copy()

    for key, version, payload in events.values():
        existing = result.get(key)

        if existing is None or version > existing[1]:
            result[key] = (key, version, payload)

    return "APPLIED", result


def row_differences(expected, actual):
    """Compare complete rows and preserve duplicate multiplicity."""

    expected_counts = Counter(
        normalize_row(row) for row in expected
    )

    actual_counts = Counter(
        normalize_row(row) for row in actual
    )

    return {
        "missing": expected_counts - actual_counts,
        "unexpected": actual_counts - expected_counts,
    }


class ReplayModel:
    """Single-session reference state with explicit rollback."""

    def __init__(self, initial_rows=()):
        self._committed = index_target(initial_rows)
        self._pending = None

    @property
    def rows(self):
        current = (
            self._pending
            if self._pending is not None
            else self._committed
        )
        return sorted(current.values())

    @property
    def committed_rows(self):
        return sorted(self._committed.values())

    def begin(self):
        if self._pending is not None:
            raise RuntimeError("Transaction already active")

        self._pending = self._committed.copy()
        return "OK"

    def rollback(self):
        if self._pending is None:
            raise RuntimeError("No active transaction")

        self._pending = None
        return "OK"

    def commit(self):
        if self._pending is None:
            raise RuntimeError("No active transaction")

        self._committed = self._pending
        self._pending = None
        return "OK"

    def apply(self, batch):
        in_transaction = self._pending is not None

        current = (
            self._pending if in_transaction else self._committed
        )

        status, result = apply_batch(current, batch)

        if status == "APPLIED":
            if in_transaction:
                self._pending = result
            else:
                self._committed = result

        return status

    def execute(self, step):
        operation = step["op"]

        if operation == "apply":
            return self.apply(step["batch"])

        if operation == "begin":
            return self.begin()

        if operation == "rollback":
            return self.rollback()

        if operation == "commit":
            return self.commit()

        raise ValueError(f"Unsupported operation: {operation}")
