# AWS RDS PostgreSQL to Snowflake Postgres Migration Guide

A step-by-step guide to migrating an AWS RDS for PostgreSQL database to
Snowflake Postgres with `pg_dump` and `pg_restore`.

This approach needs a planned maintenance window. It does not provide
zero-downtime replication.

> **Safety:** All hostnames, CIDRs, usernames, passwords, database names, and
> sizes below are examples. Replace them with your own values. Never commit
> credentials, production hostnames, customer data, or dump files.

## Before production

Before you touch production, run through the complete migration in a
non-production environment with a recent, production-like dataset. Test the
extensions, roles, dump, restore, settings, validation, and application
connection. Write down how long it takes, how much disk it uses, and anything
you need to fix manually.

As a rough starting point, a 100 GB database may take one to two hours for the
dump, restore, configuration, `ANALYZE`, and basic validation. Network speed,
indexes, compression, target compute, restore parallelism, and object count can
change that significantly. Use your rehearsal time to plan the real maintenance
window.

During the production migration:

1. Prepare the target and migration host before downtime starts.
2. Pause every application, worker, scheduler, webhook, import, and integration that can write to RDS.
3. Keep RDS running so `pg_dump` can connect.
4. Create one production dump and restore it once.
5. Configure and validate the target.
6. Point the application to Snowflake Postgres, test it, and resume writes.
7. Keep the source write-blocked so the databases cannot diverge.

Before you start, make sure the target PostgreSQL major version is the same as
or newer than the source. You also need one host that can reach both databases
on port `5432`.

## 1. Inventory the source

Run these queries on the RDS database:

```sql
SELECT version();

SELECT datname,
       pg_encoding_to_char(encoding) AS encoding,
       datcollate,
       datctype
FROM pg_database
WHERE datname = current_database();

SELECT pg_size_pretty(pg_database_size(current_database())) AS database_size;

SELECT extname, extversion
FROM pg_extension
ORDER BY extname;

SELECT spcname
FROM pg_tablespace
ORDER BY spcname;
```

### Optional: inspect dead tuples and index bloat

Use these checks if you want to understand where the source database is using
space. They can also explain why the restored database is much smaller. Start
with PostgreSQL's table statistics; the tuple counts are estimates:

```sql
SELECT schemaname,
       relname,
       n_live_tup,
       n_dead_tup,
       round(
         100.0 * n_dead_tup /
         NULLIF(n_live_tup + n_dead_tup, 0),
         2
       ) AS dead_tuple_percent,
       last_autovacuum,
       last_analyze
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 20;
```

If a table looks unexpectedly large, compare its table and index storage:

```sql
SELECT pg_size_pretty(pg_table_size('public.orders'::regclass))
         AS table_size,
       pg_size_pretty(pg_indexes_size('public.orders'::regclass))
         AS index_size,
       pg_size_pretty(pg_total_relation_size('public.orders'::regclass))
         AS total_size;
```

To inspect one B-tree index more closely, install `pgstattuple` on RDS if your
source version supports it. Use a role that can manage extensions:

```sql
CREATE EXTENSION IF NOT EXISTS pgstattuple;

SELECT *
FROM pgstatindex('public.idx_orders_customer_id'::regclass);
```

Many deleted pages, low `avg_leaf_density`, or high `leaf_fragmentation` can
point to index bloat. Do not rebuild an index based on one number alone.
`pgstatindex` reads the index pages, so use it only for indexes you need to
investigate and run it during a quiet period when possible. You will usually
need an administrative role or membership in `pg_stat_scan_tables`. See the
PostgreSQL
[`pgstattuple` documentation](https://www.postgresql.org/docs/current/pgstattuple.html)
and the AWS guide to
[PostgreSQL extensions on RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Appendix.PostgreSQL.CommonDBATasks.Extensions.html).

The source and target sizes will not always match. A 70 GB source can become a
10 GB target because the migration copies live data and rebuilds tables and
indexes without the accumulated unused space. That can be normal, but always
verify the row counts and required indexes.

Before you provision the target, check three compatibility areas:

- **Extensions:** confirm that every extension required by the application is [supported by Snowflake Postgres](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-extensions).
- **Restricted operations:** search the schema and application for `ALTER SYSTEM`, `CREATE TABLESPACE`, `COPY ... PROGRAM`, filesystem access, untrusted languages, foreign data wrappers, and other superuser assumptions. Review the [Snowflake Postgres role restrictions](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-roles).
- **Server settings:** record only deliberately changed RDS parameters that affect application behavior or performance. Do not copy the full parameter group.

The schema rehearsal in step 5 should catch most remaining compatibility
problems.

## 2. Provision Snowflake Postgres

Choose the migration host first. It will run `pg_dump` and `pg_restore` and must reach both databases.

For public networking, get the host's egress IP from the host itself:

```bash
curl -4 -s https://checkip.amazonaws.com
```

Use that address as a `/32` in `VALUE_LIST`. If the host uses a NAT gateway, use the NAT gateway's Elastic IP. For private connectivity, use the migration network's private CIDR and the Snowflake Postgres internal hostname. See the official [networking guide](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-network).

Keep the ingress rule narrow. Never use `0.0.0.0/0` for a database endpoint.

Run these commands in Snowflake with a role that can create network objects and
Postgres instances. See
[`CREATE POSTGRES INSTANCE`](https://docs.snowflake.com/en/sql-reference/sql/create-postgres-instance)
for the complete syntax:

```sql
USE SCHEMA YOUR_DATABASE.YOUR_SCHEMA;

CREATE NETWORK RULE POSTGRES_MIGRATION_INGRESS
  TYPE = IPV4
  MODE = POSTGRES_INGRESS
  VALUE_LIST = ('203.0.113.10/32')
  COMMENT = 'Temporary migration host ingress';

CREATE NETWORK POLICY POSTGRES_MIGRATION_POLICY
  ALLOWED_NETWORK_RULE_LIST = (
    'YOUR_DATABASE.YOUR_SCHEMA.POSTGRES_MIGRATION_INGRESS'
  )
  COMMENT = 'Restricted PostgreSQL migration access';

CREATE POSTGRES INSTANCE RDS_MIGRATION_TARGET
  COMPUTE_FAMILY = 'STANDARD_M'
  STORAGE_SIZE_GB = 100
  POSTGRES_VERSION = 17
  AUTHENTICATION_AUTHORITY = POSTGRES
  HIGH_AVAILABILITY = FALSE
  NETWORK_POLICY = 'POSTGRES_MIGRATION_POLICY'
  COMMENT = 'RDS PostgreSQL migration target';

DESCRIBE POSTGRES INSTANCE RDS_MIGRATION_TARGET;
```

Replace the example size and PostgreSQL version with the values you need. Check
the official
[instance sizes](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-instance-sizes)
before choosing compute. Save the generated administrative credentials in a
secret manager right away. If you lose them, regenerate them.

For a production database where a long recovery would be a problem, consider
setting `HIGH_AVAILABILITY = TRUE`. Snowflake adds a standby VM in another
availability zone and keeps it synchronized with the primary. If the primary
fails, Snowflake promotes the standby without changing your connection string.
Because HA runs two VMs, plan for roughly twice the **instance compute** cost.
Storage and data transfer are billed separately, so the total cost is not
exactly 2×. Check the current credit rates for your account and region. HA works
with Standard and Memory-optimized instances, but not Burstable instances. See
[High Availability](https://docs.snowflake.com/en/user-guide/snowflake-postgres/high-availability)
and [Snowflake Postgres cost evaluation](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-cost).

After the migration, you can create a read replica in Snowsight from
**Postgres → instance → Manage → Create replica**. A replica is a read-only copy
for reporting or read scaling. It does not replace HA automatic failover. The
replica uses the same storage size as the leader, can use a different compute
size, and inherits the leader's network rules. See
[Read replicas](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-create-replica).

## 3. Prepare the migration host

Connect to the host and verify disk space and network access:

```bash
ssh migration-user@migration-host.example.com

df -h
nc -zv -w 5 source-db.example.amazonaws.com 5432
nc -zv -w 5 target-instance.example.aws.postgres.snowflake.app 5432
```

Use a host close to both databases. Leave enough free disk for the compressed
dump, logs, and the extra space you observed during rehearsal.

The RDS security group must allow this host. The Snowflake network rule must contain the egress IP or private CIDR that Snowflake sees.

Define the migration variables on this host:

```bash
export SOURCE_HOST='source-db.example.amazonaws.com'
export SOURCE_PORT='5432'
export SOURCE_DB='app_db'
export SOURCE_USER='migration_user'

export TARGET_HOST='target-instance.example.aws.postgres.snowflake.app'
export TARGET_PORT='5432'
export TARGET_DB='app_db'
export TARGET_USER='app_owner'

export DUMP_DIR='/data/postgres-migration'
export DUMP_FILE="$DUMP_DIR/database.dump"
export RESTORE_JOBS='8'

mkdir -p "$DUMP_DIR"
chmod 700 "$DUMP_DIR"
```

Use PostgreSQL client tools at least as new as the source server:

```bash
pg_dump --version
pg_restore --version
psql --version
```

Store passwords in a secret manager or a temporary `~/.pgpass` file with mode `0600`:

```text
source-db.example.amazonaws.com:5432:app_db:migration_user:SOURCE_PASSWORD
target-instance.example.aws.postgres.snowflake.app:5432:postgres:snowflake_admin:ADMIN_PASSWORD
target-instance.example.aws.postgres.snowflake.app:5432:app_db:app_owner:TARGET_PASSWORD
```

Prepare a CA bundle trusted for both endpoints and use their certificate-matching
hostnames. Set its path before testing either connection:

```bash
chmod 600 ~/.pgpass
export PGSSLMODE='verify-full'
export PGSSLROOTCERT='/path/to/source-and-target-ca-bundle.pem'

psql --no-password \
  -h "$SOURCE_HOST" -p "$SOURCE_PORT" \
  -U "$SOURCE_USER" -d "$SOURCE_DB" \
  -c 'SELECT version();'

psql --no-password \
  -h "$TARGET_HOST" -p "$TARGET_PORT" \
  -U snowflake_admin -d postgres \
  -c 'SELECT version();'
```

`verify-full` checks both the certificate chain and server hostname. If either
check fails, fix the CA bundle or hostname before continuing.
See [Snowflake Postgres SSL certificates](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-ssl-certs).

## 4. Create the target database and extensions

Connect to the target `postgres` database as `snowflake_admin` with `psql`.
Create one role for ownership and restores, plus a separate application login.
Set their passwords through a controlled process such as the `\password`
command:

```sql
CREATE ROLE app_owner LOGIN;
CREATE ROLE app_user LOGIN;

\password app_owner
\password app_user
```

Create the database using the encoding and locale recorded from RDS:

```sql
CREATE DATABASE app_db
  OWNER app_owner
  TEMPLATE template0
  ENCODING 'UTF8'
  LC_COLLATE 'en_US.UTF-8'
  LC_CTYPE 'en_US.UTF-8';
```

On RDS, list installed extensions:

```sql
SELECT extname, extversion
FROM pg_extension
ORDER BY extname;
```

Connect to the new target database as `snowflake_admin` and list supported extensions:

```sql
SELECT name, default_version, installed_version
FROM pg_available_extensions
ORDER BY name;
```

Create only the extensions your application needs and Snowflake Postgres
supports:

```sql
CREATE EXTENSION IF NOT EXISTS <extension_name>;
```

If the target does not support a required extension, resolve it before you
migrate.

Connect to `app_db` as `app_owner` and prepare the application login:

```sql
REVOKE CONNECT ON DATABASE app_db FROM PUBLIC;
GRANT CONNECT ON DATABASE app_db TO app_owner, app_user;

GRANT USAGE ON SCHEMA public TO app_user;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
```

The examples assume the application uses the `public` schema. Repeat schema-specific steps for every application schema.

## 5. Rehearse in non-production

Create a disposable target database such as `app_db_rehearsal` with the same
owner, locale, and extensions as step 4. Keep the prepared production target
empty. During rehearsal, point the `SOURCE_*` variables to a non-production
database or an isolated production-like copy.

```bash
export REHEARSAL_DB='app_db_rehearsal'

pg_dump \
  --format=custom \
  --schema-only \
  --no-owner \
  --no-privileges \
  --no-tablespaces \
  --quote-all-identifiers \
  --no-password \
  -h "$SOURCE_HOST" -p "$SOURCE_PORT" \
  -U "$SOURCE_USER" -d "$SOURCE_DB" \
  -f "$DUMP_DIR/schema.dump"

set -o pipefail
pg_restore \
  --no-owner \
  --no-privileges \
  --no-tablespaces \
  --exit-on-error \
  --verbose \
  --no-password \
  -h "$TARGET_HOST" -p "$TARGET_PORT" \
  -U "$TARGET_USER" -d "$REHEARSAL_DB" \
  "$DUMP_DIR/schema.dump" \
  2>&1 | tee "$DUMP_DIR/schema-restore.log"

schema_status=${PIPESTATUS[0]}
if [ "$schema_status" -ne 0 ]; then
  echo "Schema restore failed with exit code $schema_status"
  exit "$schema_status"
fi
```

Fix every error you cannot explain and repeat the rehearsal until the restore
is clean. Then test the full dump, restore, validation, and application
connection. Record the duration and discard the rehearsal database when you are
done.

## 6. Pause production writes and create the dump

Before starting the production dump:

- put the application in maintenance or read-only mode;
- stop background workers, schedulers, imports, webhooks, and integrations;
- wait for active write transactions to finish;
- verify that no writer can reconnect.

Keep RDS running and reachable.

Check the credentials before you start the background process:

```bash
psql --no-password \
  -h "$SOURCE_HOST" -p "$SOURCE_PORT" \
  -U "$SOURCE_USER" -d "$SOURCE_DB" \
  -c 'SELECT 1;'
```

Run the dump with `nohup` so it keeps running if the SSH session disconnects.
The wrapper records the final exit code:

```bash
export PGOPTIONS='-c statement_timeout=0 -c idle_in_transaction_session_timeout=0'
rm -f "$DUMP_FILE" "$DUMP_DIR/dump.exit"

nohup bash -c '
  pg_dump \
    --format=custom \
    --compress=6 \
    --no-owner \
    --no-privileges \
    --no-tablespaces \
    --quote-all-identifiers \
    --no-password \
    -h "$SOURCE_HOST" -p "$SOURCE_PORT" \
    -U "$SOURCE_USER" -d "$SOURCE_DB" \
    -f "$DUMP_FILE"

  status=$?
  printf "%s\n" "$status" > "$DUMP_DIR/dump.exit"
  exit "$status"
' > "$DUMP_DIR/dump.log" 2>&1 &

echo $! > "$DUMP_DIR/dump.pid"
```

Monitor the process:

```bash
ps -p "$(cat "$DUMP_DIR/dump.pid")" -o pid,etime,cmd
tail -f "$DUMP_DIR/dump.log"
```

When the process finishes, verify the exit code and archive:

```bash
cat "$DUMP_DIR/dump.exit"      # must be 0
ls -lh "$DUMP_FILE"
pg_restore --list "$DUMP_FILE" > "$DUMP_DIR/archive.list"
```

If `dump.exit` is missing or nonzero, stop here. `nohup` protects the process
from a disconnected terminal, but it cannot resume a failed dump.

`pg_dump` takes a transactionally consistent snapshot and does not include
later commits. Keep production writers paused through the dump, restore, and
validation. If you cannot pause writes, use a separately designed CDC or
replication migration.

## 7. Restore to Snowflake Postgres

Use a freshly created, empty production target. If the production database was used during rehearsal, recreate it and repeat step 4.

Run the restore in `tmux`, `screen`, or a managed job. Start with a modest job
count and adjust it based on what you measured during rehearsal.

```bash
set -o pipefail
time pg_restore \
  --no-owner \
  --no-privileges \
  --no-tablespaces \
  --jobs="$RESTORE_JOBS" \
  --exit-on-error \
  --verbose \
  --no-password \
  -h "$TARGET_HOST" -p "$TARGET_PORT" \
  -U "$TARGET_USER" -d "$TARGET_DB" \
  "$DUMP_FILE" \
  2>&1 | tee "$DUMP_DIR/restore.log"

restore_status=${PIPESTATUS[0]}
if [ "$restore_status" -ne 0 ]; then
  echo "Restore failed with exit code $restore_status"
  exit "$restore_status"
fi
```

Do not combine `--single-transaction` with a parallel restore. If the restore
fails, keep the log, fix the cause, recreate an empty database, and start again.

Grant runtime access after the restore:

```sql
GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT, UPDATE
  ON ALL SEQUENCES IN SCHEMA public TO app_user;

ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA public
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO app_user;
```

Grant function execution only for functions the application actually needs.

## 8. Post-restore maintenance and configuration

The dump does not include the source optimizer statistics. Without fresh
statistics, PostgreSQL can choose slow query plans. Run `ANALYZE` as `app_owner`
after the restore. It samples the restored tables and refreshes details such as
value distributions and row-count estimates. Run it before performance tests
or production traffic. It does not change application rows. See the PostgreSQL
[`ANALYZE` documentation](https://www.postgresql.org/docs/current/sql-analyze.html).

```sql
ANALYZE;
```

Then identify materialized views that still need to be populated:

```sql
SELECT schemaname, matviewname
FROM pg_matviews
WHERE NOT ispopulated
ORDER BY 1, 2;
```

Refresh each required unpopulated materialized view explicitly:

```sql
REFRESH MATERIALIZED VIEW public.example_materialized_view;
```

RDS and Snowflake Postgres can have different defaults, especially when they
run different PostgreSQL versions. Match the behavior your application needs,
not the entire RDS parameter list.

List parameters deliberately changed in the RDS parameter group:

```bash
export RDS_PARAMETER_GROUP='your-parameter-group'

aws rds describe-db-parameters \
  --db-parameter-group-name "$RDS_PARAMETER_GROUP" \
  --source user \
  --query 'Parameters[].{Name:ParameterName,Value:ParameterValue}' \
  --output table
```

Inspect those settings on both databases:

```sql
SELECT name, setting, unit, source, context, pending_restart
FROM pg_settings
WHERE name IN (
  'statement_timeout',
  'idle_in_transaction_session_timeout',
  'timezone',
  'jit',
  'work_mem',
  'autovacuum_vacuum_scale_factor',
  'autovacuum_analyze_scale_factor'
)
ORDER BY name;
```

Apply only the settings that still make sense on the target:

| Scope | Run in | Example |
| --- | --- | --- |
| Instance | Snowflake SQL | `ALTER POSTGRES INSTANCE RDS_MIGRATION_TARGET SET POSTGRES_SETTINGS = ('work_mem' = '128MB');` |
| Database | PostgreSQL | `ALTER DATABASE app_db SET timezone = 'UTC';` |
| Role | PostgreSQL | `ALTER ROLE app_user SET statement_timeout = '10min';` |
| Session | PostgreSQL client | `SET lock_timeout = '5s';` |

Check the [supported Snowflake Postgres server settings](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-server-settings) before changing instance scope. Do not copy RDS-only extension, WAL, filesystem, memory, CPU, or storage settings. Reconnect after `ALTER DATABASE` or `ALTER ROLE` and benchmark representative queries.

## 9. Validate and switch the application

Check more than row counts:

| Area | Check |
| --- | --- |
| Structure | Schemas, tables, columns, types, defaults, indexes, constraints, views, functions, and extensions |
| Database properties | Version, encoding, locale, collation, and application-visible settings |
| Data | Exact row counts for critical tables, then checksums or row-level comparison where required |
| Target health | Invalid indexes, unvalidated constraints, stale sequences, and missing statistics |
| Access | Permissions tested with the real application login |

Run data comparisons only while source writes remain paused.

### Optional schema comparison with `migra`

Use `migra` as an optional second check for structural differences if you
already have a tested, isolated installation. The project is deprecated; never
apply its output automatically. The example compares the whole database, so
review every application schema in the declared scope and document expected
differences for managed or excluded objects.

```bash
export SOURCE_DSN="postgresql://$SOURCE_USER@$SOURCE_HOST:$SOURCE_PORT/$SOURCE_DB?sslmode=verify-full"
export TARGET_DSN="postgresql://$TARGET_USER@$TARGET_HOST:$TARGET_PORT/$TARGET_DB?sslmode=verify-full"

migra --unsafe \
  "$TARGET_DSN" "$SOURCE_DSN" \
  > "$DUMP_DIR/migra-diff.sql" \
  2> "$DUMP_DIR/migra-error.log"

migra_status=$?
```

With the target first and the source second, `migra` shows the SQL needed to
make the target match the source. Exit code `0` means no difference, `2` means
it found differences, and any other value means the comparison failed. A
missing column might appear as:

```sql
ALTER TABLE "public"."orders"
  ADD COLUMN "external_reference" text;
```

A missing index might appear as:

```sql
CREATE INDEX "orders_created_at_idx"
  ON "public"."orders" USING btree ("created_at");
```

Review the diff; do not run it automatically. The `--unsafe` flag can include
destructive statements such as dropped columns. Run the comparison once for
the whole database and reconcile the results against the declared scope. A clean
diff does not replace the other structure, data, and access checks.

Before resuming production traffic:

1. Test permissions with `app_user`.
2. Start the application against the target in an isolated environment.
3. Exercise representative reads, writes, background jobs, reports, and heavy queries.
4. Confirm monitoring, alerts, backups, and connection limits.
5. Save the validation results.

After validation passes, update the application's database connection, then
restart the application instances and connection pools. Run one controlled
read/write smoke test before you resume web traffic, workers, schedulers,
webhooks, and integrations. Keep RDS write-blocked.

The maintenance window ends when every application component is using the target successfully.

## 10. Cleanup

The dump and logs can contain production data. After the required retention period:

```bash
if [ -z "${DUMP_DIR:-}" ] || [ "$DUMP_DIR" = "/" ]; then
  echo "Refusing cleanup because DUMP_DIR is empty or unsafe"
  exit 1
fi

rm -f \
  "$DUMP_FILE" \
  "$DUMP_DIR/schema.dump" \
  "$DUMP_DIR/archive.list" \
  "$DUMP_DIR/dump.log" \
  "$DUMP_DIR/dump.pid" \
  "$DUMP_DIR/dump.exit" \
  "$DUMP_DIR/schema-restore.log" \
  "$DUMP_DIR/restore.log" \
  "$DUMP_DIR/migra-diff.sql" \
  "$DUMP_DIR/migra-error.log"

unset SOURCE_HOST SOURCE_PORT SOURCE_DB SOURCE_USER
unset TARGET_HOST TARGET_PORT TARGET_DB TARGET_USER
unset REHEARSAL_DB RESTORE_JOBS RDS_PARAMETER_GROUP
unset SOURCE_DSN TARGET_DSN PGOPTIONS PGSSLMODE PGSSLROOTCERT
```

Remove only the temporary migration entries from `~/.pgpass`. Rotate the
migration credentials. Remove the migration-only CIDR after you confirm the
permanent application network policy works. Delete temporary disks according
to your data-retention policy.

## Common failures

| Symptom | Likely cause | Action |
| --- | --- | --- |
| Connection hangs | Network rule, policy, routing, or RDS security group mismatch | Verify the migration host's actual egress IP and both database rules |
| `pg_dump` refuses the source | Client is older than the source server | Install a client at least as new as the source |
| Permission denied during restore | Source ownership or superuser assumption | Keep `--no-owner --no-privileges` and pre-create supported extensions |
| Tablespace creation fails | Target does not expose the source filesystem layout | Keep `--no-tablespaces` |
| Duplicate-object errors | Target was not empty | Recreate the database and restore again |
| Restore appeared successful but objects are missing | `tee` hid the original exit status | Use `set -o pipefail` and check `PIPESTATUS` as shown |
| Queries are slow after restore | Statistics or runtime settings differ | Run `ANALYZE`, compare deliberate settings, and inspect query plans |
| Row counts differ | Source accepted writes after the dump snapshot | Keep all production writers paused and compare the same snapshot |

## References

- [Create a Snowflake Postgres instance](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-create-instance)
- [Snowflake Postgres instance sizes](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-instance-sizes)
- [Snowflake Postgres networking](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-network)
- [Snowflake Postgres roles and restrictions](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-roles)
- [Snowflake Postgres extensions](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-extensions)
- [Snowflake Postgres server settings](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-server-settings)
- [Snowflake Postgres High Availability](https://docs.snowflake.com/en/user-guide/snowflake-postgres/high-availability)
- [Snowflake Postgres read replicas](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-create-replica)
- [Snowflake Postgres cost evaluation](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-cost)
- [Snowflake Postgres SSL certificates](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-ssl-certs)
- [AWS `describe-db-parameters`](https://docs.aws.amazon.com/cli/latest/reference/rds/describe-db-parameters.html)
- [PostgreSQL extensions on Amazon RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Appendix.PostgreSQL.CommonDBATasks.Extensions.html)
- [PostgreSQL `pg_dump`](https://www.postgresql.org/docs/current/app-pgdump.html)
- [PostgreSQL `pg_restore`](https://www.postgresql.org/docs/current/app-pgrestore.html)
- [PostgreSQL `ANALYZE`](https://www.postgresql.org/docs/current/sql-analyze.html)
- [PostgreSQL `pgstattuple`](https://www.postgresql.org/docs/current/pgstattuple.html)
- [`migra`](https://github.com/djrobstep/migra)

---

Use this guide as a starting point, then adapt it to your PostgreSQL version,
database size, extensions, schemas, security controls, and maintenance window.
