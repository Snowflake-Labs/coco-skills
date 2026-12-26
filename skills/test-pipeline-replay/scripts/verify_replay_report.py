"""Verify native Snowflake replay observations against frozen fixtures."""

import argparse
import json
import sys
from pathlib import Path

from reference_model import row_differences


def load_observations(path):
    """Decode the JSON wrapper returned by Snowflake CLI."""
    wrapper = json.loads(Path(path).read_text(encoding="utf-8"))

    if (
        not isinstance(wrapper, list)
        or len(wrapper) != 1
        or not isinstance(wrapper[0], dict)
        or set(wrapper[0]) != {"anonymous block"}
        or not isinstance(wrapper[0]["anonymous block"], str)
    ):
        raise ValueError("Unexpected Snowflake CLI report format")

    observations = json.loads(wrapper[0]["anonymous block"])

    if not isinstance(observations, list):
        raise ValueError("Expected an array of observations")

    return observations


def verify_observations(fixture, observations):
    """Return all detected contract violations."""
    expected = {
        (case["id"], number): step
        for case in fixture["cases"]
        for number, step in enumerate(case["steps"], start=1)
    }

    seen = set()
    errors = []

    for observation in observations:
        if (
            not isinstance(observation, dict)
            or set(observation) != {"case", "step", "status", "rows"}
            or not isinstance(observation["case"], str)
            or type(observation["step"]) is not int
            or not isinstance(observation["status"], str)
            or not isinstance(observation["rows"], list)
        ):
            errors.append(f"Malformed observation: {observation!r}")
            continue

        key = (observation["case"], observation["step"])

        if key in seen:
            errors.append(f"{key}: duplicate observation")
            continue

        seen.add(key)

        if key not in expected:
            errors.append(f"{key}: unexpected observation")
            continue

        step = expected[key]

        if observation["status"] != step["expect"]:
            errors.append(
                f"{key}: expected status {step['expect']}, "
                f"received {observation['status']}"
            )

        try:
            for row in observation["rows"]:
                if (
                    not isinstance(row, list)
                    or len(row) != 3
                    or not isinstance(row[0], str)
                    or type(row[1]) is not int
                    or type(row[2]) is not int
                ):
                    raise ValueError(f"Invalid row: {row!r}")

            differences = row_differences(
                step["expected_rows"], observation["rows"]
            )

            if differences["missing"] or differences["unexpected"]:
                errors.append(f"{key}: row mismatch: {differences}")

        except (TypeError, ValueError) as exc:
            errors.append(f"{key}: {exc}")

    for key in sorted(set(expected) - seen):
        errors.append(f"{key}: missing observation")

    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()

    try:
        fixture = json.loads(args.fixtures.read_text(encoding="utf-8"))
        observations = load_observations(args.report)
        errors = verify_observations(fixture, observations)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    expected_count = sum(
        len(case["steps"]) for case in fixture["cases"]
    )

    print(f"Expected observations: {expected_count}")
    print(f"Received observations: {len(observations)}")
    print(f"Contract violations: {len(errors)}")

    if errors:
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1

    print(f"PASS: All {expected_count} observations matched")
    print(f"PASS: All {len(fixture['cases'])} replay scenarios verified")

    return 0


if __name__ == "__main__":
    sys.exit(main())
