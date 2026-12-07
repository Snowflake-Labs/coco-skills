# RDS to Snowflake Postgres assessment and validation

This report covers the checks listed below using the available evidence. Its findings on migration success and data equivalence are advisory.

Remove sections not relevant to the requested task. Fill evidence gaps with
`not supplied` or `not checked`; never invent results.

## Outcome

- Task: assessment / runbook / rehearsal validation / migration validation
- Assessment: ready for rehearsal / blocked / incomplete / not requested
- Validation: passed for declared scope / failed / incomplete / not requested
- Reason and limits:

## Scope and evidence

- Source and target aliases, database, environments and versions:
- Collector/dump/validation identities and effective visibility:
- Schemas, objects, exclusions and owner acceptance:
- Required check depth (counts, full/sampled content, special objects):
- Evidence collection times, provenance (executed / supplied / assumed):
- Run/archive identity, checksum, tool versions, exit statuses and logs:
- Baseline and source/target writer-fencing evidence (`documented fencing` / `immutable baseline` / `assumed (local)` with how established):
- Documentation URLs and lookup dates:

## Findings

| Severity | Object or requirement | Evidence | Impact | Remediation / next check | Owner |
| --- | --- | --- | --- | --- | --- |

## Coverage manifest

One row per required check/object pair. Use `passed`, `failed`, `skipped`, or
`not checked`. Record accepted exclusions separately; do not silently remove
objects from the denominator. Link restricted evidence rather than copying rows.

Strength: `full-content` (every row compared), `weak-digest` (count plus
order-independent hash; keyless tables, matviews, sparse-key fallback),
`count-only`, `metadata-only`, or `none`. Only `full-content` supports a
full-data claim.

| Object | Check | Baseline | Method and coverage | Strength | Status | Evidence path | Difference / limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |

- In-scope objects / objects assessed:
- Required checks: passed / failed / skipped / not checked; of the passed, full-content / weak-digest / other:
- Accepted differences and exclusions, rationale and approving owner:

## Rehearsal and operator handoff

- Runbook path and unfilled environment-specific inputs:
- Measured phase timings, capacity peaks and production-window calculation:
- Outstanding compatibility, grants, settings and application checks:
- Cutover owner, writer-fencing plan and abort deadline:
- Recovery before target writes / reconciliation after target writes:
- Backup, HA, monitoring and retention evidence or pending decisions:
- Next actions and owners:
