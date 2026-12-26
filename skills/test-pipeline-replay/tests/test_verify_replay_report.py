"""Regression tests for independent replay report verification."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from verify_replay_report import load_observations, verify_observations

FIXTURE = json.loads(
    (ROOT / "tests" / "fixtures.json").read_text(encoding="utf-8")
)


def control_observations():
    return [
        {
            "case": case["id"],
            "step": number,
            "status": step["expect"],
            "rows": copy.deepcopy(step["expected_rows"]),
        }
        for case in FIXTURE["cases"]
        for number, step in enumerate(case["steps"], start=1)
    ]


class ReplayReportVerifierTests(unittest.TestCase):

    def setUp(self):
        self.observations = control_observations()

    def assert_violation(self, message):
        errors = verify_observations(FIXTURE, self.observations)
        self.assertTrue(errors)
        self.assertTrue(
            any(message in error for error in errors),
            errors,
        )

    def test_valid_report(self):
        self.assertEqual(
            verify_observations(FIXTURE, self.observations), []
        )

    def test_order_independence(self):
        self.observations.reverse()
        for observation in self.observations:
            observation["rows"].reverse()

        self.assertEqual(
            verify_observations(FIXTURE, self.observations), []
        )

    def test_missing_observation(self):
        self.observations.pop()
        self.assert_violation("missing observation")

    def test_duplicate_observation(self):
        self.observations.append(copy.deepcopy(self.observations[0]))
        self.assert_violation("duplicate observation")

    def test_unexpected_observation(self):
        self.observations.append(
            {"case": "UNKNOWN", "step": 1, "status": "OK", "rows": []}
        )
        self.assert_violation("unexpected observation")

    def test_incorrect_status(self):
        self.observations[0]["status"] = "CONFLICT"
        self.assert_violation("expected status")

    def test_missing_row(self):
        self.observations[0]["rows"].pop()
        self.assert_violation("row mismatch")

    def test_duplicate_row(self):
        rows = self.observations[0]["rows"]
        rows.append(copy.deepcopy(rows[0]))
        self.assert_violation("row mismatch")

    def test_unexpected_row(self):
        self.observations[0]["rows"].append(["Z", 1, 999])
        self.assert_violation("row mismatch")

    def test_incorrect_payload(self):
        self.observations[0]["rows"][0][2] = 999
        self.assert_violation("row mismatch")

    def test_invalid_row_type(self):
        self.observations[0]["rows"][0][1] = True
        self.assert_violation("Invalid row")

    def test_invalid_step_type(self):
        self.observations[0]["step"] = True
        self.assert_violation("Malformed observation")

    def test_valid_cli_wrapper(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"

            path.write_text(
                json.dumps(
                    [{"anonymous block": json.dumps(self.observations)}]
                ),
                encoding="utf-8",
            )

            self.assertEqual(load_observations(path), self.observations)

    def test_invalid_cli_wrapper(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            path.write_text("[]", encoding="utf-8")

            with self.assertRaises(ValueError):
                load_observations(path)

    def test_malformed_inner_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"

            path.write_text(
                json.dumps([{"anonymous block": "invalid JSON"}]),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_observations(path)


if __name__ == "__main__":
    unittest.main()
