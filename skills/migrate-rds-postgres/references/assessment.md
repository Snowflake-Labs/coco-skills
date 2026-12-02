# Migration assessment

## Evidence and operating limits

Identify both endpoints independently using established connection aliases,
database, server version, current role, and primary/replica status. Recheck
identity before each collection. A database name alone is not endpoint proof.
Record collection time, environment, role, and collector exit status. Catalog
outputs can contain proprietary object names; keep them in restricted storage.

The bundled inventory collector is a catalog baseline, not an exhaustive
compatibility scanner. Check its queries against the actual server version
and adapt them where needed. Snowflake Postgres currently offers target major
versions 16, 17, and 18; confirm current availability in the
[Snowflake documentation](https://docs.snowflake.com/en/user-guide/snowflake-postgres/about#postgres-versions).
This target version range does not define the supported RDS source range;
assess source/client compatibility and any major-version upgrade separately.
It uses a read-only transaction, a 30-second statement timeout and a 2-second
lock timeout. If it fails, retain the partial output as incomplete and identify
the failed query. Do not silently drop unavailable checks or increase limits.

Start without scanning application tables. Source sizes and statistics inform
planning; `n_live_tup` and planner estimates are not exact row counts.
Do not install `pgstattuple` or scan indexes merely to explain a size difference.

## Inventory and decisions

| Area | Evidence to collect | Decision |
| --- | --- | --- |
| Versions | Server and `psql`, `pg_dump`, `pg_restore` versions | Target major must be at least source major for this workflow; prefer a client suite matching target major, verified compatible with source and archive |
| Scope | All non-system schemas, objects, relation kinds, partitions, inheritance, extension ownership, explicit exclusions | Every object requires a migration disposition; extension membership is not an automatic exclusion |
| Properties | Encoding, locale provider, locale/collation names and versions, timezone | Verify target availability and behavior; do not silently substitute locale or dismiss collation differences |
| Extensions | Installed versions, dependencies, extension-managed data and target available versions | Confirm support on actual target; unsupported required functionality blocks readiness until resolved |
| Access | Owners, memberships, grants, default privileges, policies, RLS, security-definer functions | Map source ownership and runtime privileges explicitly; RDS admin privileges are not portable |
| Special objects | Large objects, foreign tables/servers, publications/subscriptions, event triggers, custom types/languages and tablespaces | Identify data outside the ordinary dump and restricted operations; assign explicit treatment |
| Application | All writers, connection pools, workers, schedulers, integrations, required queries, cross-database/external dependencies | Name the operator responsible for fencing each writer and testing each dependency |
| Settings | Deliberate RDS parameter overrides plus database/role settings | Map behavior by supported scope; do not copy the whole RDS parameter group |
| Capacity | Database/table/index sizes, migration disk, target storage/compute, available connections | Size from rehearsal, with headroom for dump, restore, indexes, logs, and validation |
| Operations | Downtime budget, RPO/RTO, source recovery evidence, target backups, HA, monitoring | Require operator decisions and evidence; don't choose production defaults from examples |

Use `pg_catalog` for object inventory. `information_schema` visibility depends
on privileges and can hide objects. Even catalog access does not prove the
collector can read all application rows or large objects. Check effective
permissions for the dump and validation identities, including forced RLS and
large-object privileges. Do not weaken RLS or accept a filtered export to make
the checks pass.

For structure collect schema-only DDL supplied by the operator, or catalog
definitions of columns, defaults/generated expressions, types, constraints,
indexes, views, routines, triggers, and policies. The baseline collector's
object list does not substitute for those definitions. Inspect SQL and
application dependencies for superuser/filesystem assumptions, untrusted
languages, `COPY ... PROGRAM`, `ALTER SYSTEM`, and extension calls. A text
search is a lead to review, not proof of compatibility.

Record deliberate RDS settings from operator-supplied AWS output, or use an
authorized read-only AWS CLI call:

```bash
aws rds describe-db-parameters \
  --db-parameter-group-name '<established-parameter-group>' \
  --source user \
  --query 'Parameters[].{Name:ParameterName,Value:ParameterValue}'
```

Use the actual AWS profile/region and inspect per-database and per-role
overrides as well. Never collect role password hashes.

## Connectivity and target readiness

Check from the intended migration host, not the developer laptop: reachability
to both endpoints, actual egress IP/private routing, RDS security groups,
Snowflake ingress policy, and TLS hostname verification with the correct CA.
Use `verify-full` for production connections. Do not broaden ingress to
`0.0.0.0/0` or fall back to unverified TLS to bypass a failed check.

Keep Snowflake account roles and PostgreSQL roles separate. `snowflake_admin`
is privileged but is not a full PostgreSQL superuser. Target support is proven
by the actual target's catalogs and successful rehearsal, not an extension
name on a generic list. With no target yet, report checks as pending.

## Readiness result

- `ready for rehearsal`: required assessment evidence is present, no unresolved
  blockers, and an operator-owned rehearsal can test remaining risks.
- `blocked`: an observed incompatibility or operating requirement prevents the
  proposed method, such as an unsupported required extension or insufficient
  downtime for the measured process.
- `incomplete`: critical evidence is missing, stale, inaccessible, or assumed.

An observed blocker takes precedence over missing evidence; report both.
For each finding include evidence, impact, remediation/next check, and owner.
Prefer a demonstrated blocker over a long speculative compatibility checklist.

## Authoritative references

Look up current versions and record the access date in the assessment:

- [Snowflake Postgres extensions](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-extensions)
- [Snowflake Postgres roles](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-roles)
- [Snowflake Postgres settings](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-server-settings)
- [Snowflake Postgres networking](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-network)
- [Snowflake Postgres SSL](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-ssl-certs)
- [Snowflake Postgres sizes](https://docs.snowflake.com/en/user-guide/snowflake-postgres/postgres-instance-sizes)
- [RDS extensions](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Appendix.PostgreSQL.CommonDBATasks.Extensions.html)
- [RDS parameter inspection](https://docs.aws.amazon.com/cli/latest/reference/rds/describe-db-parameters.html)
