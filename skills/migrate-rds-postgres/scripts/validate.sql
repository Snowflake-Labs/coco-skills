-- Comparison collector: run with IDENTICAL settings on source and target, then diff the outputs.
-- Read-only; scans data. Agree a scan budget first (see references/validation.md).
-- Requires psql 13+. Use an identity that can read every in-scope table; one unreadable
-- table aborts the run (nonzero exit, partial output). schema_pattern is an UNANCHORED
-- regex: use '^app$', not 'app'. A nonzero psql exit (error, timeout, missing privilege) means
-- the comparison is incomplete; never treat partial output as a pass.
--
-- Optional variables (psql -v name=value):
--   schema_pattern   regex on schema names to compare           (default '.*')
--   chunk            key-range width for keyed content digests  (default 50000)
--   stmt_timeout     per-statement timeout                      (default '20min')
--   work_mem         session work_mem for digest sorts          (default '64MB')
--   max_ranges       keyed tables needing more ranges than this fall back to the
--                    weak digest (sparse keys); reported as 'range_plan' (default 20000)
--   temp_file_limit  e.g. '256MB'; superuser-only setting, skipped if unset
--
-- Output has no timestamps so `diff source.txt target.txt` is meaningful. Expected
-- differences: server version, owners/grantors under approved role mapping.
-- Methods and limits:
--   keyed digest   tables with a single-column integer primary key: per-range row
--                  count + md5 over per-row md5(row::text) in key order. If the key
--                  span needs more than max_ranges ranges (sparse keys such as
--                  snowflake ids), the table gets the weak digest instead.
--   weak digest    other tables and materialized views: row count + SUM of 64-bit
--                  row hashes. Order-independent and multiplicity-sensitive, but
--                  NOT cryptographic: triage evidence only, not a full-content claim.
--   not compared   partitioned parents (check their partitions), large-object
--                  contents, tables the identity cannot read in full (RLS), and
--                  tables whose primary key exceeds bigint range handling.
\set ON_ERROR_STOP on
\pset pager off
\pset format unaligned
\pset fieldsep '|'
\pset footer off
\if :{?schema_pattern} \else \set schema_pattern '.*' \endif
\if :{?chunk} \else \set chunk 50000 \endif
\if :{?stmt_timeout} \else \set stmt_timeout '20min' \endif
\if :{?work_mem} \else \set work_mem '64MB' \endif
\if :{?max_ranges} \else \set max_ranges 20000 \endif
SELECT (:'chunk' ~ '^[1-9][0-9]{0,17}$' AND :'max_ranges' ~ '^[1-9][0-9]{0,8}$') AS vars_ok \gset
\if :vars_ok \else
  \echo chunk and max_ranges must be positive integers; refusing to run
  SELECT 1/0;
\endif

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = :'stmt_timeout';
SET LOCAL lock_timeout = '2s';
SET LOCAL work_mem = :'work_mem';
SET LOCAL search_path = pg_catalog;
SET LOCAL TimeZone = 'UTC';
SET LOCAL DateStyle = 'ISO, MDY';
SET LOCAL IntervalStyle = 'postgres';
SET LOCAL extra_float_digits = 3;
SET LOCAL bytea_output = 'hex';
SET LOCAL lc_monetary = 'C';
\if :{?temp_file_limit}
SET LOCAL temp_file_limit = :'temp_file_limit';
\endif

\echo === identity (version may legitimately differ) ===
SELECT current_setting('server_version') AS server_version,
       pg_is_in_recovery() AS is_replica;
\echo === settings in effect ===
SELECT :'schema_pattern' AS schema_pattern, :chunk AS chunk, :max_ranges AS max_ranges, :'stmt_timeout' AS stmt_timeout;
\echo === read visibility (RLS tables are only fully compared with a bypass identity) ===
SELECT r.rolsuper OR r.rolbypassrls AS identity_bypasses_rls,
       (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relrowsecurity AND c.relkind IN ('r','p')
          AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema') AS rls_tables_in_scope
FROM pg_roles r WHERE r.rolname = current_user;

\echo === extensions ===
SELECT e.extname, e.extversion, n.nspname AS schema
FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace ORDER BY 1;

\echo === relations ===
SELECT n.nspname, c.relname, c.relkind, c.relispartition, c.relrowsecurity, c.relforcerowsecurity
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND c.relkind IN ('r','p','v','m','S','f')
ORDER BY 1, 2;

\echo === ownership (compare through the approved role mapping) ===
SELECT n.nspname, c.relname, pg_get_userbyid(c.relowner) AS owner
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND c.relkind IN ('r','p','v','m','S','f')
ORDER BY 1, 2;

\echo === columns ===
SELECT n.nspname, c.relname, row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum) AS pos,
       a.attname, format_type(a.atttypid, a.atttypmod) AS type, a.attnotnull,
       a.attidentity, a.attgenerated, pg_get_expr(d.adbin, d.adrelid) AS default_expr,
       (SELECT collname FROM pg_collation WHERE oid = a.attcollation AND a.attcollation <> t.typcollation) AS collation
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
JOIN pg_type t ON t.oid = a.atttypid
LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND c.relkind IN ('r','p','v','m','f')
ORDER BY 1, 2, 3;

\echo === indexes ===
SELECT i.schemaname, i.tablename, i.indexname, i.indexdef
FROM pg_indexes i
WHERE i.schemaname ~ :'schema_pattern' AND i.schemaname !~ '^pg_' AND i.schemaname <> 'information_schema'
ORDER BY 1, 2, 3;

\echo === constraints ===
SELECT n.nspname, c.relname, k.conname, k.contype, k.convalidated, pg_get_constraintdef(k.oid) AS def
FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2, 3;

\echo === triggers ===
SELECT n.nspname, c.relname, t.tgname, t.tgenabled, pg_get_triggerdef(t.oid) AS def
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE NOT t.tgisinternal AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2, 3;

\echo === routines (non-extension; definition hash) ===
SELECT n.nspname, p.proname, pg_get_function_identity_arguments(p.oid) AS args, p.prokind,
       md5(pg_get_functiondef(p.oid)) AS def_md5
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE p.prokind IN ('f','p') AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e')
ORDER BY 1, 2, 3;

\echo === views and materialized views (definitions) ===
SELECT n.nspname, c.relname, c.relkind, CASE WHEN c.relkind = 'm' THEN c.relispopulated END AS populated,
       pg_get_viewdef(c.oid, true) AS def
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('v','m') AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2;

\echo === policies ===
SELECT schemaname, tablename, policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname ~ :'schema_pattern' AND schemaname !~ '^pg_' AND schemaname <> 'information_schema'
ORDER BY 1, 2, 3;

\echo === enums and domains ===
SELECT n.nspname, t.typname, t.typtype,
       CASE t.typtype WHEN 'e' THEN (SELECT string_agg(e.enumlabel, ',' ORDER BY e.enumsortorder) FROM pg_enum e WHERE e.enumtypid = t.oid)
                      ELSE format_type(t.typbasetype, t.typtypmod) END AS detail
FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
WHERE t.typtype IN ('e','d') AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2;

\echo === table/schema/sequence grants ===
SELECT n.nspname, c.relname, c.relkind,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END AS grantee,
       a.privilege_type, a.is_grantable
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL aclexplode(c.relacl) a
WHERE c.relkind IN ('r','p','v','m','S','f')
  AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2, 4, 5;
SELECT nspname, nspacl::text AS schema_acl FROM pg_namespace
WHERE nspname ~ :'schema_pattern' AND nspname !~ '^pg_' AND nspname <> 'information_schema' ORDER BY 1;

\echo === sequences: definition and ownership ===
SELECT schemaname, sequencename, data_type, start_value, min_value, max_value, increment_by, cycle, cache_size
FROM pg_sequences
WHERE schemaname ~ :'schema_pattern' AND schemaname !~ '^pg_' AND schemaname <> 'information_schema'
ORDER BY 1, 2;
SELECT sn.nspname AS seq_schema, s.relname AS sequence, d.deptype,
       tn.nspname AS owner_schema, t.relname AS owner_table, d.refobjsubid AS owner_column_pos
FROM pg_class s JOIN pg_namespace sn ON sn.oid = s.relnamespace
JOIN pg_depend d ON d.classid = 'pg_class'::regclass AND d.objid = s.oid
 AND d.refclassid = 'pg_class'::regclass AND d.deptype IN ('a','i')
JOIN pg_class t ON t.oid = d.refobjid JOIN pg_namespace tn ON tn.oid = t.relnamespace
WHERE s.relkind = 'S' AND sn.nspname ~ :'schema_pattern' AND sn.nspname !~ '^pg_' AND sn.nspname <> 'information_schema'
ORDER BY 1, 2;
\echo === sequences: last_value and is_called (read from the sequence; never nextval) ===
SELECT format('SELECT %L AS sequence, last_value, is_called FROM %I.%I', n.nspname || '.' || c.relname, n.nspname, c.relname)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'S' AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY n.nspname, c.relname
\gexec

\echo === large objects (count only; contents NOT compared) ===
SELECT count(*) AS large_object_count FROM pg_largeobject_metadata;

\echo === health (expect no rows) ===
SELECT 'invalid_or_unready_index' AS problem, i.indexrelid::regclass::text AS object
FROM pg_index i JOIN pg_class c ON c.oid = i.indrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE (NOT i.indisvalid OR NOT i.indisready) AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'unvalidated_constraint', k.conrelid::regclass::text || '.' || k.conname
FROM pg_constraint k JOIN pg_namespace n ON n.oid = k.connamespace
WHERE NOT k.convalidated AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'unpopulated_matview', schemaname || '.' || matviewname FROM pg_matviews
WHERE NOT ispopulated AND schemaname ~ :'schema_pattern' AND schemaname !~ '^pg_' AND schemaname <> 'information_schema'
ORDER BY 1, 2;

\echo === content manifest: planned method per relation (see range_plan below for sparse-key fallback) ===
WITH rel AS (
  SELECT n.nspname, c.relname, c.relkind, c.relispartition, k.keycol
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  LEFT JOIN LATERAL (
    SELECT a.attname AS keycol FROM pg_constraint p
    JOIN pg_attribute a ON a.attrelid = p.conrelid AND a.attnum = p.conkey[1]
    WHERE p.conrelid = c.oid AND p.contype = 'p' AND array_length(p.conkey, 1) = 1
      AND a.atttypid IN ('int2'::regtype, 'int4'::regtype, 'int8'::regtype)) k ON true
  WHERE c.relkind IN ('r','m','p') AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema')
SELECT nspname, relname, relkind,
       CASE WHEN relkind = 'p' THEN 'NOT COMPARED (partitioned parent; see partitions)'
            WHEN keycol IS NOT NULL THEN 'keyed range digest on ' || keycol
            ELSE 'weak multiset digest' END AS method
FROM rel ORDER BY 1, 2;

\echo === content: exact counts and digests (one block per relation) ===
WITH rel AS (
  SELECT n.nspname, c.relname, k.keycol
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  LEFT JOIN LATERAL (
    SELECT a.attname AS keycol FROM pg_constraint p
    JOIN pg_attribute a ON a.attrelid = p.conrelid AND a.attnum = p.conkey[1]
    WHERE p.conrelid = c.oid AND p.contype = 'p' AND array_length(p.conkey, 1) = 1
      AND a.atttypid IN ('int2'::regtype, 'int4'::regtype, 'int8'::regtype)) k ON true
  WHERE c.relkind IN ('r','m') AND n.nspname ~ :'schema_pattern' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema')
SELECT stmt FROM (
  SELECT nspname, relname, 1 AS ord,
         format($f$SELECT %3$L AS object, 'exact_count' AS check, count(*) AS n FROM ONLY %1$I.%2$I$f$,
                nspname, relname, nspname || '.' || relname) AS stmt
  FROM rel
  UNION ALL
  SELECT nspname, relname, 2,
         CASE WHEN keycol IS NOT NULL THEN
           format($f$SELECT %5$L AS object, 'range_plan' AS check, p.ranges, CASE WHEN p.ranges <= %6$s THEN 'ranges' ELSE 'sparse_key_weak_fallback' END AS status
FROM (SELECT coalesce(floor((max(%3$I)::numeric - min(%3$I)::numeric) / %4$s) + 1, 0) AS ranges FROM ONLY %1$I.%2$I) p$f$,
                  nspname, relname, keycol, :chunk, nspname || '.' || relname, :max_ranges)
         ELSE
           format($f$SELECT %3$L AS object, 'weak_multiset_digest' AS check, count(*) AS n,
  coalesce(sum(hashtextextended(x::text, 0)::numeric), 0) AS digest FROM ONLY %1$I.%2$I x$f$,
                  nspname, relname, nspname || '.' || relname)
         END
  FROM rel
  UNION ALL
  SELECT nspname, relname, 3,
         format($f$SELECT %5$L AS object, 'range_digest' AS check, b.lo AS range_start, r AS range_no, d.n, d.digest
FROM (SELECT min(%3$I)::bigint AS lo, max(%3$I)::bigint AS hi FROM ONLY %1$I.%2$I) b
CROSS JOIN LATERAL generate_series(0::bigint,
  CASE WHEN floor((b.hi::numeric - b.lo::numeric) / %4$s) + 1 <= %6$s THEN floor((b.hi::numeric - b.lo::numeric) / %4$s)::bigint ELSE -1 END) r
CROSS JOIN LATERAL (SELECT count(*) AS n, md5(coalesce(string_agg(md5(x::text), '' ORDER BY x.%3$I), '')) AS digest
  FROM ONLY %1$I.%2$I x WHERE x.%3$I >= b.lo + r * %4$s AND x.%3$I < b.lo + (r + 1) * %4$s) d
ORDER BY r$f$, nspname, relname, keycol, :chunk, nspname || '.' || relname, :max_ranges)
  FROM rel WHERE keycol IS NOT NULL
  UNION ALL
  SELECT nspname, relname, 4,
         format($f$SELECT %5$L AS object, 'weak_multiset_digest_sparse_key' AS check, s.n, s.digest
FROM (SELECT count(*) AS n, coalesce(sum(hashtextextended(x::text, 0)::numeric), 0) AS digest
      FROM ONLY %1$I.%2$I x
      WHERE (SELECT floor((max(%3$I)::numeric - min(%3$I)::numeric) / %4$s) + 1 > %6$s FROM ONLY %1$I.%2$I)) s
WHERE (SELECT floor((max(%3$I)::numeric - min(%3$I)::numeric) / %4$s) + 1 > %6$s FROM ONLY %1$I.%2$I)$f$,
                nspname, relname, keycol, :chunk, nspname || '.' || relname, :max_ranges)
  FROM rel WHERE keycol IS NOT NULL
) s ORDER BY nspname, relname, ord
\gexec

COMMIT;
\echo === end of comparison (reaching this line with exit 0 means the collection completed) ===
