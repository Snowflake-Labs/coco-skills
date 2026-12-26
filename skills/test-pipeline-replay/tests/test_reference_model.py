import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT / "scripts"))

from reference_model import ReplayModel, row_differences

FIXTURE = json.loads(
    (ROOT / "tests" / "fixtures.json").read_text(
        encoding="utf-8"
    )
)

CASES = {case["id"]: case for case in FIXTURE["cases"]}


class ReferenceModelTests(unittest.TestCase):

    def run_case(self, case_id):
        case = CASES[case_id]
        model = ReplayModel(case["initial_rows"])

        for index, step in enumerate(case["steps"], 1):
            with self.subTest(case=case_id, step=index):
                actual_status = model.execute(step)

                self.assertEqual(
                    actual_status,
                    step["expect"],
                )

                differences = row_differences(
                    step["expected_rows"],
                    model.rows,
                )

                self.assertFalse(
                    differences["missing"],
                    differences,
                )

                self.assertFalse(
                    differences["unexpected"],
                    differences,
                )

    def test_r01_initial_load(self):
        self.run_case("R01")

    def test_r02_identical_replay(self):
        self.run_case("R02")

    def test_r03_duplicate_events(self):
        self.run_case("R03")

    def test_r04_late_new_key(self):
        self.run_case("R04")

    def test_r05_stale_update(self):
        self.run_case("R05")

    def test_r06_multiple_versions(self):
        self.run_case("R06")

    def test_r07_batch_conflict(self):
        self.run_case("R07")

    def test_r08_existing_version_conflict(self):
        self.run_case("R08")

    def test_r09_rollback_retry(self):
        self.run_case("R09")

    def test_r10_empty_batch(self):
        self.run_case("R10")

    def test_duplicate_target_detection(self):
        expected = [["A", 1, 10]]
        actual = [["A", 1, 10], ["A", 1, 10]]

        diff = row_differences(expected, actual)

        self.assertEqual(diff["unexpected"][("A", 1, 10)], 1)
        self.assertFalse(diff["missing"])

    def test_missing_record_detection(self):
        diff = row_differences(
            [["A", 1, 10], ["B", 1, 20]],
            [["A", 1, 10]],
        )

        self.assertEqual(diff["missing"][("B", 1, 20)], 1)

    def test_incorrect_value_detection(self):
        diff = row_differences(
            [["A", 2, 20]],
            [["A", 1, 10]],
        )

        self.assertTrue(diff["missing"])
        self.assertTrue(diff["unexpected"])

    def test_transaction_state(self):
        model = ReplayModel([["A", 1, 10]])

        model.begin()
        model.apply([["A", 2, 20]])

        self.assertEqual(model.rows, [("A", 2, 20)])
        self.assertEqual(model.committed_rows, [("A", 1, 10)])

        model.rollback()

        self.assertEqual(model.rows, [("A", 1, 10)])

        model.begin()
        model.apply([["A", 2, 20]])
        model.commit()

        self.assertEqual(model.committed_rows, [("A", 2, 20)])

    def test_duplicate_initial_target_rejected(self):
        with self.assertRaises(ValueError):
            ReplayModel([["A", 1, 10], ["A", 2, 20]])


if __name__ == "__main__":
    unittest.main()
