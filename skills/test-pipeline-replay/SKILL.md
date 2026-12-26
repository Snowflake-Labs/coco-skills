---
name: test-pipeline-replay
id: test-pipeline-replay
title: Test Pipeline Replay
summary: Generate isolated Snowflake regression tests for replay, duplicate events, stale updates, conflicts, and rollback.
description: "Use when testing replay correctness in a Snowflake incremental MERGE pipeline that maintains one current record per business key. Generates deterministic synthetic replay scenarios, validates native Snowflake observations against expected outcomes, and produces evidence of correctness or contract violations. Triggers: pipeline replay testing, incremental MERGE regression test, idempotency testing, duplicate events, stale updates, conflicting versions, rollback and retry. Does not execute production pipelines or prove distributed exactly-once processing."
tools:
  - bash
  - read
  - write
prompt: Generate a replay regression test for my Snowflake incremental MERGE pipeline, including duplicates, stale updates, conflicts, and rollback.
language: en
status: beta
authors: [Thirupathi Gankidi]
type: community
categories: [data-engineering, data-quality, testing]
---

# Test Pipeline Replay

Generate a reproducible regression harness for a versioned,
current-state incremental Snowflake pipeline.

## Applicability

Use this skill when the pipeline contract includes:

- One current row per business key.
- A positive integer source version per key.
- An integer payload in the synthetic test representation.
- Exact duplicates that must be idempotent.
- Older versions that must not overwrite newer records.
- Conflicting versions that must reject the batch atomically.

The included implementation is a reference pipeline. Passing its
tests does not establish that an existing user pipeline is correct.

Do not use this skill for production data, SCD Type 2 history,
deletes, event-time watermarks, distributed exactly-once delivery,
or external side effects.

## Prerequisites

Python 3.12 or later is required for local generation and verification.
No third-party Python packages are required.

Native validation requires an authenticated Snowflake CLI connection,
an authorized non-production database and schema, an existing
warehouse, and an appropriately restricted role.

## Safety and execution boundaries

- Default to generating an offline test artifact.
- Use only synthetic data and uniquely named temporary tables.
- Never create, replace, alter, or drop permanent objects.
- Never copy production records into the harness.
- Never request or expose passwords, private keys, or OAuth tokens.
- Do not create accounts, warehouses, databases, schemas, or roles.
- Do not guess connection settings or select a privileged role.
- Before native execution, obtain explicit confirmation of the
  connection context, temporary-table writes, and possible credits.
- Use a restricted development role with secondary roles disabled.
- Never execute user-supplied or modified SQL automatically.
- Stop if SQL contains unrecognized statements, external references,
  or operations outside the isolated test tables.
- Preserve fixture expectations independently of actual observations.

## Workflow

### 1. Confirm the contract

Confirm that the pipeline maintains one current row per business key
using comparable source versions. Explain unsupported behavior.

If the pipeline contract differs materially, stop and explain why
the included regression scenarios are not applicable.

### 2. Generate the regression harness

Follow [references/usage.md](references/usage.md).

Generate a new SQL artifact in a user-approved local output directory.
The reference harness includes ten scenarios and fourteen observations.

### 3. Adapt pipeline logic when requested

Show developers how to adapt the isolated render_apply_sql function
in a separate local copy of the skill.

Preserve the fixtures and independent verifier. Use only the supplied
temporary target and batch tables.

Require manual review of adapted source and SQL. Do not import
arbitrary SQL or execute an adapted candidate automatically.

Label results as reference tests unless candidate code was tested.

### 4. Execute native validation

After explicit approval, use the authorized development connection
as described in the usage reference.

Keep the harness in one session. Do not wrap the whole script in a
single transaction. Capture actual observations as JSON.

Authentication, permissions, SQL execution, or capture failures
must be reported as NOT RUN or INCOMPLETE, not PASS.

### 5. Independently verify observations

Use scripts/verify_replay_report.py against the frozen fixtures.

Report the implementation tested, observation counts, detected
contract violations, incorrect or missing rows, overall verdict,
and paths to SQL and verification evidence.

A PASS requires complete observations and zero violations.
Never change expected outcomes solely to make a test pass.

## Examples

**Request:** Generate replay tests for my versioned Snowflake table.

**Result:** A synthetic SQL harness and instructions for adapting
the isolated pipeline operation without accessing production records.

**Request:** Test whether an old event can overwrite a newer version.

**Result:** Scenario R05 compares the target row against the
independently defined expected version.

**Request:** Can I execute this against production?

**Result:** Decline production execution and propose an isolated
non-production harness with synthetic data.

## Limitations

Passing these scenarios provides evidence only for the tested
implementation and contract.

Rollback is tested within a single session. Process crashes,
distributed recovery, concurrency, historical event identity,
and external side effects are outside scope.
