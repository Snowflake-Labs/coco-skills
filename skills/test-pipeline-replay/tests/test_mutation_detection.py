"""Controlled defects for validating replay test sensitivity."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from reference_model import (
    ReplayModel,
    apply_batch,
    index_target,
    normalize_row,
    row_differences,
)

CASES = json.loads(
    (ROOT / "tests" / "fixtures.json").read_text(
        encoding="utf-8"
    )
)["cases"]


class DefectivePipeline:
    """Test-only pipeline simulator with one intentional defect."""

    def __init__(self, initial_rows, mutation):
        self.mutation = mutation
        self._committed = [
            normalize_row(row) for row in initial_rows
        ]
        self._pending = None

    @property
    def rows(self):
        return list(
            self._pending
            if self._pending is not None
            else self._committed
        )

    def execute(self, step):
        op = step["op"]

        if op == "begin":
            if self._pending is not None:
                raise RuntimeError("Transaction already active")

            self._pending = self._committed.copy()
            return "OK"

        if op == "rollback":
            if self._pending is None:
                raise RuntimeError("No active transaction")

            self._pending = None
            return "OK"

        if op == "commit":
            if self._pending is None:
                raise RuntimeError("No active transaction")

            self._committed = self._pending
            self._pending = None
            return "OK"

        if op != "apply":
            raise ValueError(f"Unsupported operation: {op}")

        current = self.rows
        target = index_target(current)

        batch = [
            normalize_row(row) for row in step["batch"]
        ]

        # M04: discard conflicting events rather than rejecting.
        if self.mutation == "M04":
            accepted = {}

            for row in batch:
                key, version, value = row
                identity = (key, version)
                existing = target.get(key)

                if (
                    existing is not None
                    and existing[1] == version
                    and existing != row
                ):
                    continue

                accepted.setdefault(identity, row)

            batch = list(accepted.values())

        status, proposed = apply_batch(target, batch)

        if status == "CONFLICT":
            return status

        result = list(proposed.values())

        # M01: append every accepted source row.
        if self.mutation == "M01":
            result = current + batch

        # M02: apply the latest batch version even if it is stale.
        elif self.mutation == "M02":
            latest = {}

            for row in batch:
                key = row[0]

                if (
                    key not in latest
                    or row[1] > latest[key][1]
                ):
                    latest[key] = row

            proposed.update(latest)
            result = list(proposed.values())

        # M03: insert extra source rows for previously unseen keys.
        elif self.mutation == "M03":
            new_rows = [
                row for row in batch
                if row[0] not in target
            ]

            new_keys = {row[0] for row in new_rows}

            for key in new_keys:
                new_rows.remove(proposed[key])

            result.extend(new_rows)

        if self._pending is None:
            self._committed = result
        else:
            self._pending = result

            # M05: persist changes before transaction completion.
            if self.mutation == "M05":
                self._committed = result.copy()

        return status


def run_scenario(case, mutation=None):
    """Return the first observed contract violation."""

    if mutation is None:
        pipeline = ReplayModel(case["initial_rows"])
    else:
        pipeline = DefectivePipeline(
            case["initial_rows"],
            mutation,
        )

    for index, step in enumerate(case["steps"], 1):
        actual_status = pipeline.execute(step)

        differences = row_differences(
            step["expected_rows"],
            pipeline.rows,
        )

        if (
            actual_status != step["expect"]
            or differences["missing"]
            or differences["unexpected"]
        ):
            return {
                "case": case["id"],
                "step": index,
                "expected_status": step["expect"],
                "actual_status": actual_status,
                "differences": differences,
            }

    return None


def scan_scenarios(mutation=None):
    detected = {}

    for case in CASES:
        failure = run_scenario(case, mutation)

        if failure is not None:
            detected[case["id"]] = failure

    label = mutation or "CONTROL"

    print(
        f"\n{label}: "
        f"{len(detected)} of {len(CASES)} scenarios detected "
        f"a contract violation",
        flush=True,
    )

    for case_id, failure in detected.items():
        print(
            f"  {case_id}, step {failure['step']}: "
            f"expected={failure['expected_status']}, "
            f"actual={failure['actual_status']}, "
            f"diff={failure['differences']}",
            flush=True,
        )

    return detected


class MutationDetectionTests(unittest.TestCase):

    def test_control(self):
        self.assertEqual(scan_scenarios(), {})

    def test_m01_append_only(self):
        detected = scan_scenarios("M01")
        self.assertIn("R02", detected)

    def test_m02_stale_update(self):
        detected = scan_scenarios("M02")
        self.assertIn("R05", detected)

    def test_m03_missing_deduplication(self):
        detected = scan_scenarios("M03")
        self.assertIn("R03", detected)

    def test_m04_ignored_conflicts(self):
        detected = scan_scenarios("M04")
        self.assertIn("R07", detected)
        self.assertIn("R08", detected)

    def test_m05_premature_commit(self):
        detected = scan_scenarios("M05")
        self.assertIn("R09", detected)


if __name__ == "__main__":
    unittest.main()
