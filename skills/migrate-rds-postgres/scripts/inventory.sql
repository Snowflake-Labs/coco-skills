-- Baseline catalog inventory, run separately on each endpoint.
-- Verify catalog compatibility with the actual source and target versions.
-- Metadata only; no application data scans, mutations, or password hashes.
-- A nonzero psql exit means collection is incomplete, including partial output.
\set ON_ERROR_STOP on
\pset pager off
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL lock_timeout = '2s';

\echo === Identity and database properties ===
SELECT clock_timestamp() AS collected_at, current_database(), current_user,
       current_setting('server_version') AS server_version,
       current_setting('server_version_num') AS server_version_num,
       pg_is_in_recovery() AS is_replica;
SELECT datname, pg_encoding_to_char(encoding) AS encoding,
       datcollate, datctype, pg_database_size(oid) AS database_bytes
FROM pg_database WHERE datname = current_database();

\echo === Installed and available extensions ===
SELECT e.extname, e.extversion, n.nspname AS extension_schema
FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
ORDER BY 1;
SELECT name, default_version, installed_version
FROM pg_available_extensions ORDER BY 1;

\echo === Schemas and relation manifest ===
SELECT nspname, pg_get_userbyid(nspowner) AS owner, nspacl
FROM pg_namespace
WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
ORDER BY 1;
SELECT n.nspname, c.relname, c.relkind, c.relpersistence,
       c.relispartition, pg_get_userbyid(c.relowner) AS owner,
       c.relrowsecurity, c.relforcerowsecurity, c.relacl,
       e.extname AS member_of_extension
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_depend d ON d.classid = 'pg_class'::regclass
  AND d.objid = c.oid AND d.objsubid = 0 AND d.deptype = 'e'
  AND d.refclassid = 'pg_extension'::regclass
LEFT JOIN pg_extension e ON e.oid = d.refobjid
WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2;

\echo === Inheritance and partition edges ===
SELECT pn.nspname AS parent_schema, p.relname AS parent_name,
       cn.nspname AS child_schema, c.relname AS child_name
FROM pg_inherits i
JOIN pg_class p ON p.oid = i.inhparent
JOIN pg_namespace pn ON pn.oid = p.relnamespace
JOIN pg_class c ON c.oid = i.inhrelid
JOIN pg_namespace cn ON cn.oid = c.relnamespace
WHERE pn.nspname !~ '^pg_' AND pn.nspname <> 'information_schema'
ORDER BY 1, 2, 3, 4;

\echo === Role attributes and memberships (no password hashes) ===
SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb,
       rolcanlogin, rolreplication, rolbypassrls, rolconnlimit, rolconfig
FROM pg_roles ORDER BY 1;
SELECT pg_get_userbyid(roleid) AS granted_role,
       pg_get_userbyid(member) AS member, admin_option
FROM pg_auth_members ORDER BY 1, 2;

\echo === Role and database setting overrides ===
SELECT CASE WHEN s.setdatabase = 0 THEN 'ALL'
            ELSE d.datname END AS database_name,
       CASE WHEN s.setrole = 0 THEN 'ALL'
            ELSE pg_get_userbyid(s.setrole) END AS role_name,
       s.setconfig
FROM pg_db_role_setting s
LEFT JOIN pg_database d ON d.oid = s.setdatabase
WHERE s.setdatabase = 0 OR d.datname = current_database()
ORDER BY 1, 2;

\echo === Tablespaces and selected effective settings ===
SELECT spcname, pg_get_userbyid(spcowner) AS owner
FROM pg_tablespace ORDER BY 1;
SELECT name, setting, unit, source, context, pending_restart
FROM pg_settings
WHERE name IN ('TimeZone', 'statement_timeout', 'lock_timeout',
  'idle_in_transaction_session_timeout', 'jit', 'work_mem',
  'autovacuum_vacuum_scale_factor', 'autovacuum_analyze_scale_factor')
ORDER BY 1;
COMMIT;
\echo === Baseline inventory collection completed; schema and data checks still required ===
