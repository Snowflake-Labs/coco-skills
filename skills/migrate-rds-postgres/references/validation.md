# Migration validation

## Establish comparability first

Record the run/archive identity, source/target endpoint identities, roles,
versions, full object manifest, comparison settings, and evidence timestamps.
Require either documented source write fencing through the dump and comparison
with target writers fenced too, or an identified immutable source baseline
corresponding to the dump and stable target. Timestamps or LSNs alone do not
prove writer fencing or row equality. If the source changed after the dump,
report final equivalence as incomplete; live counts are only observations.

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

## Content comparison design

Agree the method per table and record full versus sampled coverage:

- With a stable unique key, compare all columns in bounded key ranges. Check
  key coverage in both directions and per-range counts so missing ranges or
  extra rows cannot disappear behind matching totals.
- Without a key, compare a multiset of canonical full rows, preserving duplicate
  multiplicity. Sorting/deduplication or `EXCEPT` without `ALL` can hide losses.
- Define column order and unambiguous encoding, including NULL versus empty
  values, delimiters, binary data, timestamps/timezones, numeric/float special
  values, arrays, JSON versus JSONB semantics, and custom/extension types.
  Fix session settings; use a tested canonicalization compatible with both
  versions. Ambiguous text concatenation is not a valid row fingerprint.
- Prefer chunked cryptographic digests for compact comparison evidence, with
  counts and deterministic membership/order. Digests provide probabilistic
  integrity evidence, not mathematical proof; mismatch investigation needs
  row-level comparison. Do not export raw customer rows into a chat or repo.
- Sampling is useful for triage but cannot support a full-content claim.
  Record sampled keys/ranges and fraction. Unsupported types or unscanned
  ranges remain `not checked`, never silently dropped from the fingerprint.

This skill defines the comparison requirements; it does not ship a universal
row-hashing implementation. If a suitable comparator is unavailable, generate
a table-specific plan and mark content checks incomplete. Do not invent hashes
or imply the inventory collector performed data validation.

## Read-only diagnostic examples

Run through `psql -X --no-password`, with `ON_ERROR_STOP` enabled, on the
identified target. Adapt scope and timeouts to the approved budget:

```sql
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL lock_timeout = '2s';

SELECT n.nspname, t.relname AS table_name, i.relname AS index_name,
       x.indisvalid, x.indisready
FROM pg_index x
JOIN pg_class i ON i.oid = x.indexrelid
JOIN pg_class t ON t.oid = x.indrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND (NOT x.indisvalid OR NOT x.indisready)
ORDER BY 1, 2, 3;

SELECT n.nspname, c.relname, k.conname, k.contype
FROM pg_constraint k
JOIN pg_class c ON c.oid = k.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND NOT k.convalidated
ORDER BY 1, 2, 3;

SELECT schemaname, matviewname
FROM pg_matviews
WHERE NOT ispopulated
ORDER BY 1, 2;
COMMIT;
```

Empty diagnostic results do not prove all expected objects exist. Never call
`nextval`/`setval` during validation or auto-repair a sequence. `MAX(id)` alone
cannot establish sequence correctness for negative increments, cycling,
cached allocations, empty tables or non-column sequence use.

## Result rules

- `passed for declared scope`: every required check passed against a comparable
  baseline; list exact coverage, accepted differences and method limits.
- `failed`: a required comparison or operational check has an observed failure;
  include failures even when other checks are incomplete.
- `incomplete`: no observed required failure, but baseline, coverage, permissions,
  application results or other required evidence is missing.

A full-data claim requires full content coverage for every in-scope data object,
not only successful counts. A narrower check can pass only when explicitly
declared as that narrower task; e.g. “row-count validation passed; full migration
validation incomplete.” The output is evidence for an operator decision, not
permission to cut over. Recheck baseline validity if either side accepted writes.

## References

- [PostgreSQL catalogs](https://www.postgresql.org/docs/17/catalogs.html)
- [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)
- [PostgreSQL large objects](https://www.postgresql.org/docs/17/largeobjects.html)
- [PostgreSQL sequence behavior](https://www.postgresql.org/docs/17/functions-sequence.html)
