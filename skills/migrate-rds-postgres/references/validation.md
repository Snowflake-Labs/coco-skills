# Migration validation

## Establish comparability first

Record the run/archive identity, source/target endpoint identities, roles,
versions, full object manifest, comparison settings, and evidence timestamps.
Require either documented source write fencing through the dump and comparison
with target writers fenced too, or an identified immutable source baseline
corresponding to the dump and stable target. Timestamps or LSNs alone do not
prove writer fencing or row equality. If the source changed after the dump,
report final equivalence as incomplete; live counts are only observations.

Disposable local rehearsal exception: when both databases are throwaway
containers or instances reachable only by the operator, with no application,
scheduler, integration, replication or other client, "no writers by construction"
is an acceptable baseline. Record it as an operator-stated assumption, say how
it was established (no published ports, no other clients connected, source never
written after the dump), and report the baseline as `assumed (local)`. Optional
corroboration: compare source `pg_stat_database` `tup_inserted/updated/deleted`
before the dump and after the comparison (reads do not change them). This never
applies to RDS, shared, or production endpoints, which need documented fencing
or an immutable baseline; without it the result is `incomplete`.

For an independently reviewed CDC migration, assess supplied evidence without
claiming this dump/restore workflow validates replication catch-up.

Set a scan budget, query timeout, lock timeout, and execution window before
full counts or content scans. Use read-only transactions and a sufficiently
privileged, approved validation identity. Do not run expensive scans merely
because catalog access was authorized. A timeout is an unchecked result, not
an empty table or an invitation to disable timeouts.

## Coverage manifest

Enumerate all in-scope objects before comparing, using the source inventory
and archive contents where available. Reconcile missing and unexpected target
objects. Include every check/object pair, evidence, baseline, method, status,
and limitation. Counts of “tables checked” need the denominator. Scope excludes
only explicitly accepted objects, never objects that failed to collect.

| Area | Required comparison and failure interpretation |
| --- | --- |
| Structure | Compare schemas, columns/order/types, defaults, identity/generated definitions, types/domains/enums, partitions/inheritance, constraints, indexes, routines, triggers, views/materialized views, RLS/policies, and required extensions |
| Data | Exact row counts for every in-scope ordinary table and physical partition, followed by declared content comparisons; estimates and matching counts do not prove equal values |
| Sequences | Compare definition, ownership, `last_value` and `is_called` under quiescence, and relationship to dependent data; account for increment, bounds, cycling and application sequence use |
| Large objects | Inventory OIDs, content length/content comparison and mapped ACLs; table row checks cannot establish their presence or correctness |
| Access | Compare approved ownership/ACL/default-privilege mappings and policies; test effective access with application identity rather than admin identity alone |
| Target health | Check invalid/unready indexes, unvalidated constraints, required matview population and maintenance evidence; compare pre-existing source states explicitly |
| Application/operations | Obtain representative read/write/job test outcomes, supported settings, connection-limit, monitoring and recovery evidence; distinguish operator evidence from checks actually executed |

Avoid double-counting parent/child tables: counts of a partitioned parent and
its partitions overlap, as do inherited table scans. Use per-storage-table
`ONLY` counts or an explicitly documented logical grouping. Safely quote
schema/table identifiers when generating queries; use `format('%I.%I', ...)`
or a driver's identifier API, never raw identifier concatenation.

Normalize only justified structural differences, such as deliberate role
mapping or managed extension versions. Preserve raw evidence and the mapping
rule. Version-specific `pg_dump` output noise is not automatically a schema
defect; matching object counts are not proof that definitions match.
Do not apply schema-diff output. Deprecated `migra` is an optional additional
check only if the operator already has a tested, isolated installation.

## Content comparison

Use [validate.sql](../scripts/validate.sql) as the comparison collector. Run it
with identical settings on source and target, keep each exit status, and diff the
outputs (no timestamps; version and role-mapped owner/grant lines may differ):

```bash
umask 077
psql -X --no-password --dbname='service=<alias>' -v schema_pattern='^app$' -v chunk=50000 \
  -v stmt_timeout=20min -v temp_file_limit=256MB \
  --file='<skill-directory>/scripts/validate.sql' > '<restricted-output-directory>/<side>-compare.txt'
```

- Metadata (extensions, relations, columns, indexes, constraints, triggers,
  routines, views, policies, enums/domains, grants, sequences, health) is an exact
  text comparison. Sequence `last_value`/`is_called` are read from the sequence
  relation; never call `nextval`/`setval` or auto-repair a sequence.
- Tables with a single-column integer primary key get exact counts and per-key-range
  md5 digests of every row: full-content evidence, and a mismatch localizes to a range.
- Keyless tables and materialized views get a **weak** order-independent digest
  (count plus summed 64-bit row hashes): triage only, not a full-content pass.
  Keyed tables whose key span needs more than `max_ranges` ranges (sparse ids,
  default 20000) fall back to the same weak digest; the `range_plan` rows show
  which tables did.
- Stay `not checked`: partitioned parents (their partitions are checked),
  large-object contents (count only), RLS-filtered rows without a bypass identity,
  roles/passwords, application behavior.
- Digests need identical column order and types, so resolve structural diffs first.
  A nonzero exit, timeout, or temp-file-limit error is incomplete, never a pass.
  A pass also needs the final `=== end of comparison` line in BOTH outputs: two
  outputs truncated at the same point diff as identical.
- Operating cautions: the script reads every row (count plus digest), in one
  long `REPEATABLE READ` transaction that holds a snapshot (delays vacuum on a
  live source), so run it in the agreed window. `stmt_timeout` applies per table,
  not per range; a timeout or an unreadable table aborts the whole run with no
  resume, so use an identity that can read everything and size `stmt_timeout`
  from the rehearsal. Default `chunk` 50000 times `max_ranges` 20000 gives full
  digests only up to a 10^9 key span; denser or larger tables silently get the
  weak digest unless you raise `chunk` or `max_ranges` (check `range_plan`).
  Partition children usually have composite keys and so get the weak digest.
  RLS tables are silently filtered without a bypass identity (see the
  read-visibility rows); `chunk`/`max_ranges` are validated as integers and
  `schema_pattern` is an unanchored regex (`^app$`).
  Digests are probabilistic evidence; investigate mismatches row by row, and do
  not export raw customer rows into chat or a repo.
- Sampling supports triage only; record sampled keys/fraction. Unscanned ranges or
  unsupported types remain `not checked`. Any other comparator needs deterministic
  canonical encoding (NULL/empty, binary, timezones, floats, JSON, extension types),
  counts, and multiset semantics; never invent hashes or imply the inventory
  collector validated data. Empty results do not prove expected objects exist, and
  `MAX(id)` alone cannot establish sequence correctness.

## Result rules

- `passed for declared scope`: every required check passed against a comparable
  baseline; list exact coverage, accepted differences and method limits.
- `failed`: a required comparison or operational check has an observed failure;
  include failures even when other checks are incomplete.
- `incomplete`: no observed required failure, but baseline, coverage, permissions,
  application results or other required evidence is missing.

A full-data claim requires full content coverage for every in-scope data object,
not only successful counts. Only rows with strength `full-content` count toward
it: `weak-digest` (keyless tables, matviews, sparse-key fallback), `count-only`
and `metadata-only` rows keep a full-data claim incomplete unless a
table-specific comparison supplements them. A narrower check can pass only when explicitly
declared as that narrower task; e.g. “row-count validation passed; full migration
validation incomplete.” The output is evidence for an operator decision, not
permission to cut over. Recheck baseline validity if either side accepted writes.

## References

- [PostgreSQL catalogs](https://www.postgresql.org/docs/17/catalogs.html)
- [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)
- [PostgreSQL large objects](https://www.postgresql.org/docs/17/largeobjects.html)
- [PostgreSQL sequence behavior](https://www.postgresql.org/docs/17/functions-sequence.html)
