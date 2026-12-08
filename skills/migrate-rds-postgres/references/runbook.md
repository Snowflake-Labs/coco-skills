# Operator runbook preparation

Generate a runbook for the established environment. Commands in this file are
patterns to adapt and review, not permission to run them. Keep provisioning,
restore, maintenance, write tests, and cutover as operator actions in v1.

## Preconditions and rehearsal

1. Record source and target identities, versions, full object scope, exclusions,
   ownership/privilege mappings, required extensions, locale, and settings.
2. Have the operator prepare a migration host reaching both databases with
   verified TLS, restricted credentials, enough disk and target connections,
   and a durable job runner (`tmux`, `screen`, or a managed job).
3. Prepare separate disposable rehearsal and empty production destinations.
   Record expected bootstrap extensions/objects; do not count them as accidental
   target contamination. Never clear an existing database automatically.
4. Rehearse schema compatibility, then full dump/restore, configuration,
   validation, and representative application behavior using an isolated,
   production-like source. Production data handling requires the operator's
   existing controls. Capture actual durations, disk peaks, and resource load.
5. Size the production window from the measured critical path, including
   fencing/draining writers, dump, restore, grants/configuration, `ANALYZE`,
   validation, pool restarts, smoke tests, and explicit operator contingency.
   Do not use a generic hours-per-GB promise.

Before recommending cutover, require named owners, a recovery plan and usable
source backup/PITR evidence, application tests, target backup/HA decisions,
monitoring, and a deadline for aborting within the maintenance window.
Before fencing writers, have the operator finish preparing the production
target and confirm the dump and restore identities can connect from the
migration host.

## Dump/restore command generation

Use a fresh run directory with restrictive permissions, unique archive paths,
secure libpq service definitions, and a compatible client suite. Never overwrite
the last known good archive. Record the command without secrets, tool versions,
start/end times, exit codes, archive checksum, and associated logs in a run
manifest. A checksum tracks archive integrity; it does not prove row equality.

Default full-database pattern for operator execution:

```bash
pg_dump --dbname='service=source_migration' \
  --format=custom --quote-all-identifiers --no-password \
  --file='<new-run-directory>/database.dump'

pg_restore --list '<new-run-directory>/database.dump' \
  > '<new-run-directory>/archive.list'

pg_restore --dbname='service=target_migration' \
  --no-owner --no-privileges --no-tablespaces \
  --jobs='<rehearsed-job-count>' --exit-on-error --verbose --no-password \
  '<new-run-directory>/database.dump' \
  > '<new-run-directory>/restore.log' 2>&1
```

Each command is gated on the preceding command's recorded zero exit status.
Capture dump stderr too. The restore identity must be the intended mapped
owner, or use a rehearsed `--role` mapping. Suppressed source owners, ACLs, and
tablespaces require explicit target equivalents; they are not verified by the
archive restore. The full dump covers only one database, not cluster globals.
Do not replay RDS managed roles or blanket `pg_dumpall` output into the target.

Client and role prerequisites (record the results in the run manifest):

- Run `pg_dump`/`pg_restore` from a client whose major version is at least the
  source server's (`pg_dump` refuses an older client) and at least the target's
  where practical; check `pg_dump --version` against `SHOW server_version` on
  both. A mismatched host client is the usual cause. Use a matching container or
  package rather than the host default.
- Restore from an archive file, not stdin: parallel restore (`--jobs`) requires
  a seekable file, and a retained file is needed for reruns and checksums. Copy
  the archive into the restore environment and verify its checksum there.
- The defaults above skip owners and ACLs, so no source roles are needed to
  restore. If you drop `--no-privileges` (or restore a dump containing `GRANT`/
  `ALTER ... OWNER`), every referenced role must already exist on the target or
  `--exit-on-error` aborts the restore. List referenced roles with
  `pg_restore --list` plus the source `aclexplode`/owner inventory, and have the
  operator create the approved target roles before restoring.
- Build an explicit mapping table (source role -> target role, owner, grants,
  default privileges) from the inventory, review it, and apply it after the
  restore. It is not produced by `pg_restore`, and the validation collector
  compares grants/owners only after that mapping.

Capacity preflight (operator, before the dump; record figures in the run manifest).
A disk-full error mid-run leaves a partial archive or target: discard it and
rerun on a fresh target after fixing capacity, never resume or patch it.

- **Archive:** free space on the archive volume at least the source
  `pg_database_size()` as an upper bound (compressed custom-format archives are
  usually smaller, but measure in the rehearsal). Dump and restore hosts both need
  it if the file is copied.
- **Target data:** free space at least the source database size plus headroom
  for index builds, `maintenance_work_mem` spills, and WAL up to `max_wal_size`
  (plan roughly 1.5x to 2x the source size until the rehearsal measures it).
- **Validation:** `validate.sql` sorts per key range and may spill; budget
  temp space on both sides (set `temp_file_limit` where permitted) and a
  nonzero exit from a spill or disk-full error means incomplete, never a pass.
- **Containers and VMs:** check the filesystem the database actually writes to,
  not the host disk. For Docker use `docker system df` and `df -h` inside the
  container; the Docker VM disk is a separate, often smaller, limit shared with
  every other project's volumes. Do not delete other projects' volumes to make room.
- **Read-only checks:** `SELECT pg_size_pretty(pg_database_size(current_database()));`,
  `df -h <archive-volume> <data-directory>`, and the target's provisioned storage.

Generate schema rehearsal by adding `--schema-only` to a separate archive;
it cannot test data loading, large objects, sequence state, or data-dependent
constraints. Preserve all application schemas by default. If filters are
requested, enumerate their dependency and large-object consequences explicitly.
Handle extension creation/configuration and extension-owned data in rehearsal;
do not silently remove conflicting archive entries.

Use `--exit-on-error`; a partially restored database is not a successful retry
base. Parallel restore cannot use `--single-transaction`. Prefer direct log
redirection; if generating Bash pipelines, enable `pipefail` and capture
`PIPESTATUS` immediately. Do not emit Bash-only status handling for zsh/sh.
`nohup` protects against terminal loss, not process failure or archive resumption.

## Maintenance-window invariants

The operator must fence all application and non-application writers, including
schedulers, integrations, maintenance jobs affecting user data, and DDL; drain
existing write transactions and verify writers cannot reconnect. An idle
`pg_stat_activity` snapshot or one read-only session is not a write fence.
Keep the source running and reachable for the dump.

The dump represents one consistent snapshot; commits afterward are absent.
Keep both source and target application writers fenced throughout dump,
restore, and baseline comparison. If source writes resume, abandon the claim
of a final matching baseline and require a new plan/baseline. Independent
repeatable-read snapshots on two changing databases are not a shared snapshot.

If the required outage is unacceptable, stop the dump/restore recommendation
and explain the need for a separately scoped replication design. Snowflake
Postgres supports external logical replication; this skill does not configure
it or promise its coverage of sequences, DDL, or large objects.

## Post-restore and handoff

Have the operator apply mapped grants and default privileges for each actual
object-creating role/schema, supported application settings, `ANALYZE`, and
necessary materialized-view refreshes. Do not copy RDS WAL, filesystem,
superuser, or hardware-specific settings wholesale. Record command outcomes.

Run baseline validation before application writes. Have the operator test the
real application role in an isolated rehearsal; production smoke writes occur
only at an explicitly owned cutover stage. Even rolled-back writes can advance
sequences or cause external side effects. Reconcile any smoke-test changes
before interpreting later comparisons.

The handoff lists connection/secret changes, all pools and services to restart,
controlled read/write tests, monitoring thresholds, and the operator who may
resume each workload. Source writes remain fenced after switching to target.

## Failure and recovery

| Boundary | Required operator action |
| --- | --- |
| Dump missing/failed or archive inspection failed | Preserve evidence; do not restore or switch; resolve cause before a fresh dump |
| Restore failed partway | Preserve logs, identify cause, prepare a fresh target through a separately reviewed operator action, rerun and revalidate; do not auto-drop or retry into partial state |
| Validation failed or incomplete | Keep cutover on hold; list the exact mismatch or missing evidence |
| Before any target application writes | Operator may abort to the unchanged source under the documented fencing/connection plan |
| After any target application writes | Stop and define reconciliation/recovery; redirecting traffic to the old source can discard new writes |

Cleanup is a separate operator action after the retention/recovery period:
archives, logs, temporary credentials, disks and migration-only ingress.
Do not delete the source or evidence as part of assessment/validation.

## References

Use the documentation version matching the client suite when adapting commands:

- [PostgreSQL 17 pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html)
- [PostgreSQL 17 pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html)
- [Snowflake Postgres logical replication](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-logical-replication)
- [Snowflake Postgres high availability](https://docs.snowflake.com/en/user-guide/snowflake-postgres/high-availability)
