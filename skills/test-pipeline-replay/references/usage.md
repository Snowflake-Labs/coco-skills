# Pipeline Replay Usage

## Local regression tests

Run from the skill directory:

    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
      -s tests -p 'test_*.py' -v

## Generate the reference harness

Create an independent output directory outside the repository.

    RUN_DIR="$(mktemp -d)"
    export RUN_DIR

    PYTHONDONTWRITEBYTECODE=1 python3 scripts/replay_sql.py \
      --output "$RUN_DIR/replay.sql"

Review the generated SQL before execution.
The generator does not connect to Snowflake.

## Scenario inventory

| ID | Scenario |
|---|---|
| R01 | Initial incremental load |
| R02 | Replay an identical committed batch |
| R03 | Identical duplicate events |
| R04 | First-seen key with a lower source version |
| R05 | Out-of-order stale update |
| R06 | Multiple versions within one batch |
| R07 | Conflicting versions within one batch |
| R08 | Conflict with the current target version |
| R09 | Transaction rollback and retry |
| R10 | Empty incremental batch |

R04 demonstrates that versions belonging to different keys must not
be compared as a global cutoff.

The reference contract preserves the newest version per key.
Conflicts are checked within the incoming batch and against the
current target version, not an unbounded historical event ledger.

## Execute in Snowflake

Select an existing, authorized non-production connection.

Set these shell variables to the actual approved values:

- REPLAY_CONN: Snowflake CLI connection profile.
- REPLAY_DB: development database.
- REPLAY_SCHEMA: development schema.
- REPLAY_WH: approved warehouse.
- REPLAY_ROLE: restricted development role.

Confirm the connection context, temporary-table writes and possible
credit usage before execution.

Use a fresh connection with secondary roles disabled.

    snow sql \
      --connection "$REPLAY_CONN" \
      --database "$REPLAY_DB" \
      --schema "$REPLAY_SCHEMA" \
      --warehouse "$REPLAY_WH" \
      --role "$REPLAY_ROLE" \
      --secondary-roles NONE \
      --no-single-transaction \
      --filename "$RUN_DIR/replay.sql" \
      --format JSON \
      --silent > "$RUN_DIR/observations.json"

Stop if execution fails. Temporary tables are session-scoped.

## Verify actual results

    PYTHONDONTWRITEBYTECODE=1 python3 \
      scripts/verify_replay_report.py \
      --fixtures tests/fixtures.json \
      --report "$RUN_DIR/observations.json"

A successful reference run reports:

    Expected observations: 14
    Received observations: 14
    Contract violations: 0
    PASS: All 14 observations matched
    PASS: All 10 replay scenarios verified

Exit code 1 indicates contract violations or invalid input.

## Adapt an existing incremental pipeline

Make a separate local copy of the skill and review its source.

Adapt render_apply_sql in scripts/replay_sql.py to represent the
candidate operation using only the supplied temporary target and
batch identifiers and synthetic three-column schema.

The operation must set observed_status to APPLIED or CONFLICT,
preserve the surrounding transaction boundaries, and avoid all
references to production objects.

Preserve the frozen expected results and verifier.

Review the adapted implementation and generated SQL before manually
executing it with the restricted role.

This is a source-level adaptation workflow, not an automatic
arbitrary-pipeline importer.

## Developer mutation checks

The SQL generator includes three deliberately defective variants:

- unguarded-update
- oldest-version
- ignore-conflicts

For example:

    PYTHONDONTWRITEBYTECODE=1 python3 scripts/replay_sql.py \
      --variant unguarded-update \
      --output "$RUN_DIR/unguarded-update.sql"

These variants exist solely to test the harness.
Never use them as production pipeline implementations.

The verifier should reject stale overwrites in R05, oldest-version
selection in R06, and ignored conflicts in R07 and R08.

## Evidence and limitations

Retain generated SQL, observations and verification results outside
the source repository.

Do not publish connection configuration, credentials, account
identifiers or proprietary data.

A successful reference test demonstrates the reference contract,
not correctness of an untested pipeline.
