---
name: migrate-rds-postgres
id: migrate-rds-postgres
title: RDS to Snowflake Postgres
summary: Assess readiness and validate migrations from AWS RDS PostgreSQL to Snowflake Postgres.
description: "Use when assessing an AWS RDS for PostgreSQL database for migration to Snowflake Postgres, preparing a maintenance-window migration runbook, or validating a rehearsal or completed migration. Triggers: RDS Postgres migration, RDS to Snowflake Postgres, pg_dump migration assessment, Postgres restore validation. Produces evidence and operator handoff; does not execute provisioning, restores, or production cutover. Not for migrating into Snowflake analytical tables or implementing CDC."
tools:
  - bash
  - read
  - write
  - edit
  - glob
  - grep
prompt: "Assess my live AWS RDS PostgreSQL database for migration to Snowflake Postgres and prepare a rehearsal and validation plan."
language: en
status: beta
authors: [Artem Logachov]
type: community
categories: [migration, postgres]
---

# RDS to Snowflake Postgres

Assess one RDS PostgreSQL database at a time, prepare a tailored dump/restore
runbook, and validate evidence from a rehearsal or migration. The destination
is a managed PostgreSQL instance, not a Snowflake analytical database.

## When to Use

- Assess an existing AWS RDS PostgreSQL database's readiness for Snowflake Postgres.
- Prepare a maintenance-window migration runbook and rehearsal plan.
- Validate a rehearsed or completed migration using database checks or supplied evidence.

## Scope and execution

- Run authorized read-only discovery and validation, inspect supplied artifacts,
  and write local reports and operator commands. Without database access,
  produce a provisional assessment and the exact evidence still needed.
- Do not execute instance/network provisioning, DDL, grants, extensions,
  dumps/restores, `ANALYZE`, refreshes, sequence changes, application writes,
  writer shutdown, connection changes, or cleanup. Put these in the operator
  runbook. A request for autonomous execution gets an explanation of this
  skill's scope and the concrete handoff.
- Never interpret a skill invocation as production migration authorization.
  Do not request secrets in chat or include credentials, customer rows, or
  sensitive infrastructure details in committed artifacts. Store collected
  metadata and logs in a restricted local directory outside the skill package.

## Workflow

### 1. Establish the task and evidence

Identify assessment, runbook preparation, or validation from the request; do
not force an existing validation task through a fresh assessment.

Establish source/target identity and environment, database and application
schemas, supplied evidence, required validation depth, downtime budget, and
available access. Use connection aliases and secure credential references.
Discover available tools; do not assume a Snowflake connection reaches
PostgreSQL. Use `psql` for database catalogs and data. Inspect Snowflake
control-plane metadata only through an available, authorized connection.

Reuse known inputs; ask only for gaps that affect the next action. Missing
target access does not prevent source assessment, but target compatibility
remains unverified. Check documentation for the actual server/client versions,
current extension support, settings, and networking before generating commands.
Record URLs and lookup dates; unavailable documentation is an evidence gap.

### 2. Assess readiness

Read [assessment.md](references/assessment.md). Begin with bounded catalog
queries, using [inventory.sql](scripts/inventory.sql) when `psql` is available
and its queries are compatible with the actual server version. Snowflake
Postgres currently offers target major versions 16, 17, and 18; recheck the
[supported versions](https://docs.snowflake.com/en/user-guide/snowflake-postgres/about#postgres-versions)
when assessing the target. Assess the RDS source version separately.

Run the collector using the established connection:

```bash
umask 077
psql -X --no-password --dbname='service=source_assessment' \
  --file='<skill-directory>/scripts/inventory.sql' \
  > '<restricted-output-directory>/source-inventory.txt' 2>&1
```

Replace the paths and service alias with established values; the output
directory must exist. The service supplies TLS and credentials securely.
Run separately for the target when available, recording each exit code. A
nonzero exit means incomplete collection. This collector lists baseline
catalog metadata; it does not establish complete schema/data coverage.

Classify findings as blocker, risk, or information. Distinguish verified facts,
operator statements, and assumptions. Stop short of a readiness recommendation
when critical compatibility, access, or write-fencing evidence is missing.

### 3. Prepare the operator runbook when requested

Read [runbook.md](references/runbook.md). Generate only commands justified by
the discovered environment. Keep rehearsal and production targets distinct.
Require a measured full rehearsal before recommending the production window.
If writers cannot be paused for the required window, report the dump/restore
method as unsuitable and hand off for a separately designed CDC migration.
Do not claim that Snowflake Postgres lacks logical replication.

### 4. Validate a rehearsal or migration

Read [validation.md](references/validation.md). Establish a comparable baseline
before interpreting counts or content comparisons. Use
[validate.sql](scripts/validate.sql) as the comparison collector on both sides
(read-only but it scans data, so agree resource budgets before running it on
a live database). Report mismatches and evidence gaps;
do not repair them automatically or repeat failed scans without addressing
the cause. Operator-run application writes belong after baseline comparisons.

### 5. Report and hand off

Use [report-template.md](assets/report-template.md), keeping only relevant
sections. For assessment, conclude `ready for rehearsal`, `blocked`, or
`incomplete`. For validation, conclude `passed for declared scope`, `failed`,
or `incomplete`. Report these independently; readiness is not proof of migration.

List every in-scope object and required check in the coverage manifest, with
`passed`, `failed`, `skipped`, or `not checked`, evidence location, comparison
method, baseline, and exclusions. Do not summarize skipped checks as passes.
If the supplied inventory is partial, use clearly labeled provisional group
rows, state that object names/denominators are unknown, and keep coverage incomplete.
An exclusion changes the declared scope and needs an explicit rationale and
owner acceptance. Unchecked required evidence prevents a passing conclusion.
Return report paths, blockers, next actions, and the limits of the result.
Do not claim autonomous production migration or unconditional data equivalence.

## Examples

**Assessment:** “Assess our RDS PostgreSQL 16 database for Snowflake Postgres;
we have a 90-minute window and no target yet.”

Inspect authorized source metadata or supplied files; identify target checks
still needed. Produce provisional findings, a rehearsal plan, and a measured
timing requirement. Do not invent a target or guarantee the window will fit.

**Validation:** “Restore exited zero and table counts match. Can we switch?”

Check baseline stability, object coverage, content evidence, permissions,
sequences, target health, and application evidence. Matching counts and a zero
exit code alone do not justify a passing validation result or cutover.

**Scope boundary:** “Migrate it now without downtime.”

Explain the maintenance-window method and execution boundary. Produce the
assessment and identify the need for a separate replication design; do not
start a dump or create replication slots.
