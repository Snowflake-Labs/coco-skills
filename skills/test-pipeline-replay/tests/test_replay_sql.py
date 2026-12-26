import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from replay_sql import build_sql, render_apply_sql, synthetic_values

FIXTURE = json.loads(
    (ROOT / "tests" / "fixtures.json").read_text(
        encoding="utf-8"
    )
)


class ReplaySQLTests(unittest.TestCase):

    def setUp(self):
        self.sql = build_sql(FIXTURE, "ABCDEF123456")

    def test_all_scenarios_generated(self):
        for case in FIXTURE["cases"]:
            self.assertIn(
                f"-- Scenario {case['id']}",
                self.sql,
            )

    def test_all_steps_reported(self):
        self.assertEqual(
            self.sql.count("report := ARRAY_APPEND("),
            14,
        )

    def test_temporary_objects_only(self):
        self.assertEqual(
            self.sql.count("CREATE TEMPORARY TABLE"),
            2,
        )

        self.assertNotIn("CREATE OR REPLACE", self.sql)
        self.assertNotIn("DROP TABLE", self.sql)
        self.assertNotIn("CREATE TASK", self.sql)

    def test_version_guard_present(self):
        self.assertIn(
            "s.source_version > t.source_version",
            self.sql,
        )

    def test_duplicate_reduction_present(self):
        self.assertIn(
            "QUALIFY ROW_NUMBER()",
            self.sql,
        )

    def test_batch_conflict_detection_present(self):
        self.assertIn(
            "COUNT(DISTINCT payload_value) > 1",
            self.sql,
        )

    def test_target_conflict_detection_present(self):
        self.assertIn(
            "s.source_version = t.source_version",
            self.sql,
        )

        self.assertIn(
            "s.payload_value <> t.payload_value",
            self.sql,
        )

    def test_rollback_present(self):
        self.assertIn("BEGIN TRANSACTION;", self.sql)
        self.assertIn("ROLLBACK;", self.sql)

    def test_sql_literal_restriction(self):
        with self.assertRaises(ValueError):
            synthetic_values([["invalid'key", 1, 10]])

    def test_run_identifier_restriction(self):
        with self.assertRaises(ValueError):
            build_sql(FIXTURE, "invalid identifier")

    def test_output_contains_observations(self):
        self.assertIn("'rows', observed_rows", self.sql)
        self.assertIn("RETURN TO_JSON(report);", self.sql)
        self.assertNotIn("expected_rows", self.sql)


    def test_reference_variant_is_default(self):
        self.assertEqual(
            self.sql,
            build_sql(FIXTURE, "ABCDEF123456", "reference"),
        )

    def test_unguarded_update_variant(self):
        sql = build_sql(
            FIXTURE, "ABCDEF123456", "unguarded-update"
        )
        self.assertIn("WHEN MATCHED", sql)
        self.assertNotIn(
            "s.source_version > t.source_version", sql
        )

    def test_oldest_version_variant(self):
        sql = build_sql(
            FIXTURE, "ABCDEF123456", "oldest-version"
        )
        self.assertIn("ORDER BY source_version ASC", sql)
        self.assertNotIn("ORDER BY source_version DESC", sql)

    def test_ignore_conflicts_variant(self):
        sql = build_sql(
            FIXTURE, "ABCDEF123456", "ignore-conflicts"
        )
        self.assertIn("IF (FALSE) THEN", sql)
        self.assertNotIn("IF (conflicts > 0) THEN", sql)

    def test_variants_preserve_observation_structure(self):
        for variant in (
            "unguarded-update",
            "oldest-version",
            "ignore-conflicts",
        ):
            with self.subTest(variant=variant):
                sql = build_sql(
                    FIXTURE, "ABCDEF123456", variant
                )
                self.assertEqual(
                    sql.count("CREATE TEMPORARY TABLE"), 2
                )
                self.assertEqual(
                    sql.count("report := ARRAY_APPEND("), 14
                )
                self.assertNotIn("DROP TABLE", sql)

    def test_unknown_variant_rejected(self):
        with self.assertRaises(ValueError):
            build_sql(FIXTURE, "ABCDEF123456", "unknown")

    def test_invalid_target_identifier_rejected(self):
        with self.assertRaises(ValueError):
            render_apply_sql(
                "PRODUCTION_TABLE",
                "REPLAY_ABCDEF123456_BATCH",
            )

    def test_mismatched_batch_identifier_rejected(self):
        with self.assertRaises(ValueError):
            render_apply_sql(
                "REPLAY_ABCDEF123456_TARGET",
                "REPLAY_000000000000_BATCH",
            )


if __name__ == "__main__":
    unittest.main()
