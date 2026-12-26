"""Generate a synthetic Snowflake replay regression test."""

import argparse
import json
import re
import uuid
from pathlib import Path

from reference_model import normalize_row

ROOT = Path(__file__).resolve().parents[1]

COLUMNS = "business_key, source_version, payload_value"


def synthetic_values(rows):
    """Serialize only validated synthetic keys and integer values."""

    values = []

    for raw_row in rows:
        key, version, payload = normalize_row(raw_row)

        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
            raise ValueError("Unsupported synthetic business key")

        if version >= 10**38 or abs(payload) >= 10**38:
            raise ValueError("Value exceeds NUMBER(38,0)")

        values.append(f"('{key}', {version}, {payload})")

    return ", ".join(values)


VARIANTS = (
    "reference",
    "unguarded-update",
    "oldest-version",
    "ignore-conflicts",
)


def render_apply_sql(target, stage, variant="reference"):
    """Render the isolated pipeline apply operation."""

    if not re.fullmatch(r"REPLAY_[A-F0-9]{12}_TARGET", target):
        raise ValueError("Invalid target identifier")

    if stage != target.removesuffix("_TARGET") + "_BATCH":
        raise ValueError("Invalid batch identifier")

    if variant not in VARIANTS:
        raise ValueError("Unsupported pipeline variant")

    statement = f"""
    SELECT COUNT(*) INTO :conflicts
    FROM (
        SELECT business_key, source_version
        FROM {stage}
        GROUP BY business_key, source_version
        HAVING COUNT(DISTINCT payload_value) > 1

        UNION ALL

        SELECT s.business_key, s.source_version
        FROM {stage} s
        JOIN {target} t
          ON s.business_key = t.business_key
         AND s.source_version = t.source_version
        WHERE s.payload_value <> t.payload_value
    ) conflict_events;

    IF (conflicts > 0) THEN
        observed_status := 'CONFLICT';
    ELSE
        MERGE INTO {target} t
        USING (
            SELECT {COLUMNS}
            FROM {stage}
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY business_key
                ORDER BY source_version DESC
            ) = 1
        ) s
        ON t.business_key = s.business_key
        WHEN MATCHED
             AND s.source_version > t.source_version
          THEN UPDATE SET
            source_version = s.source_version,
            payload_value = s.payload_value
        WHEN NOT MATCHED
          THEN INSERT ({COLUMNS})
          VALUES (
              s.business_key,
              s.source_version,
              s.payload_value
          );

        observed_status := 'APPLIED';
    END IF;"""

    # Controlled defects for testing the native regression harness.
    # These variants must never be used as production implementations.
    if variant == "unguarded-update":
        old = "             AND s.source_version > t.source_version\n"
        new = ""
    elif variant == "oldest-version":
        old = "ORDER BY source_version DESC"
        new = "ORDER BY source_version ASC"
    elif variant == "ignore-conflicts":
        old = "IF (conflicts > 0) THEN"
        new = "IF (FALSE) THEN"
    else:
        return statement

    if statement.count(old) != 1:
        raise ValueError("Expected mutation anchor not found")

    return statement.replace(old, new, 1)


def build_sql(fixture, run_id, variant="reference"):
    if variant not in VARIANTS:
        raise ValueError("Unsupported pipeline variant")
    if fixture["format_version"] != 1:
        raise ValueError("Unsupported fixture version")

    if not re.fullmatch(r"[A-F0-9]{12}", run_id):
        raise ValueError("Invalid run identifier")

    target = f"REPLAY_{run_id}_TARGET"
    stage = f"REPLAY_{run_id}_BATCH"

    sql = [
        "EXECUTE IMMEDIATE $$",
        "DECLARE",
        "    report ARRAY DEFAULT ARRAY_CONSTRUCT();",
        "    observed_rows ARRAY;",
        "    observed_status VARCHAR;",
        "    conflicts NUMBER;",
        "BEGIN",
    ]

    for table in (target, stage):
        sql.append(
            f"""    CREATE TEMPORARY TABLE {table} (
        business_key VARCHAR NOT NULL,
        source_version NUMBER(38,0) NOT NULL,
        payload_value NUMBER(38,0) NOT NULL
    );"""
        )

    for case in fixture["cases"]:
        case_id = case["id"]

        if not re.fullmatch(r"R[0-9]{2}", case_id):
            raise ValueError("Invalid case identifier")

        sql.extend([
            "",
            f"    -- Scenario {case_id}",
            "    BEGIN TRANSACTION;",
            f"    DELETE FROM {target};",
            f"    DELETE FROM {stage};",
        ])

        initial = synthetic_values(case["initial_rows"])

        if initial:
            sql.append(
                f"    INSERT INTO {target} ({COLUMNS}) "
                f"VALUES {initial};"
            )

        sql.append("    COMMIT;")

        in_transaction = False

        for number, step in enumerate(case["steps"], 1):
            operation = step["op"]

            sql.append(f"    -- {case_id}: step {number}")

            if operation == "begin":
                if in_transaction:
                    raise ValueError("Nested transaction")

                sql.extend([
                    "    BEGIN TRANSACTION;",
                    "    observed_status := 'OK';",
                ])

                in_transaction = True

            elif operation in ("rollback", "commit"):
                if not in_transaction:
                    raise ValueError("No active transaction")

                command = (
                    "ROLLBACK" if operation == "rollback"
                    else "COMMIT"
                )

                sql.extend([
                    f"    {command};",
                    "    observed_status := 'OK';",
                ])

                in_transaction = False

            elif operation == "apply":
                if not in_transaction:
                    sql.append("    BEGIN TRANSACTION;")

                sql.append(f"    DELETE FROM {stage};")

                batch = synthetic_values(step["batch"])

                if batch:
                    sql.append(
                        f"    INSERT INTO {stage} ({COLUMNS}) "
                        f"VALUES {batch};"
                    )

                sql.append(render_apply_sql(target, stage, variant))

                if not in_transaction:
                    sql.extend([
                        "    IF (observed_status = 'CONFLICT') THEN",
                        "        ROLLBACK;",
                        "    ELSE",
                        "        COMMIT;",
                        "    END IF;",
                    ])

            else:
                raise ValueError("Unsupported operation")

            # Record actual observations, not expected fixture values.
            sql.append(
                f"""
    SELECT ARRAY_AGG(
        ARRAY_CONSTRUCT(
            business_key,
            source_version,
            payload_value
        )
    ) WITHIN GROUP (
        ORDER BY business_key, source_version, payload_value
    )
    INTO :observed_rows
    FROM {target};

    report := ARRAY_APPEND(
        report,
        OBJECT_CONSTRUCT(
            'case', '{case_id}',
            'step', {number},
            'status', observed_status,
            'rows', observed_rows
        )
    );"""
            )

        if in_transaction:
            raise ValueError("Unclosed fixture transaction")

    sql.extend([
        "    RETURN TO_JSON(report);",
        "END;",
        "$$;",
    ])

    return "\n".join(sql) + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Generate isolated Snowflake replay SQL"
    )

    parser.add_argument(
        "--fixtures",
        type=Path,
        default=ROOT / "tests" / "fixtures.json",
    )

    parser.add_argument("--output", type=Path, required=True)

    parser.add_argument(
        "--variant",
        choices=VARIANTS,
        default="reference",
        help="Controlled test implementation; default is reference",
    )

    args = parser.parse_args()

    fixture = json.loads(
        args.fixtures.read_text(encoding="utf-8")
    )

    run_id = uuid.uuid4().hex[:12].upper()
    sql = build_sql(fixture, run_id, args.variant)

    with args.output.open("x", encoding="utf-8") as f:
        f.write(sql)

    print("PASS: Native Snowflake SQL generated")
    print("Run ID:", run_id)
    print("Scenarios:", len(fixture["cases"]))
    print(
        "Steps:",
        sum(len(c["steps"]) for c in fixture["cases"]),
    )
    print("Output:", args.output)


if __name__ == "__main__":
    main()
