---
name: "build-supaflow-connector"
id: "build-supaflow-connector"
title: "Build a Python Source"
summary: "Build, test and package a Python source connector using the Supaflow CLI on the development machine."
description: "Use when authoring custom Supaflow Python source connectors, integrating a new API, implementing reads, testing a source, or packaging its wheel. Requires local CoCo CLI on the development machine. Triggers: write a connector, integrate a custom API, build a source wheel."
tools: ["bash", "read", "write", "edit"]
prompt: "Build and test an Orders Python source on this machine."
language: "en"
status: "Published"
author: "Supaflow LLC"
authors: ["Supaflow LLC"]
type: "community"
categories: ["Data Engineering", "ETL"]
---

# Build a Python source connector

Run this workflow only in local CoCo CLI with a shell on the intended host. In Snowsight or a managed cloud session, stop before probing the CLI, filesystem, or Docker. Do not search the workspace or Snowflake agent catalog to identify the host. Give the local CLI handoff and continue independent hosted requests through Supaflow MCP. For Snowflake Native App agent setup use `setup-supaflow-native-app`. Local Docker deployment cannot install a custom wheel into SPCS.

Before any filesystem, scaffold, or account action, confirm the session can run commands on the intended machine and run `supaflow connectors --help`. Use the shell itself to establish the machine identity and execute the probe. A device link, shared folder, filesystem extension or similarly named MCP tool does not satisfy this check. If the host shell or probe is unavailable, do not try a scaffold or any fallback through those tools. If the CLI or authoring commands are unavailable, report the missing capability and stop the build. Continue any independently requested hosted Supaflow operations using the connected app.

Standalone source authoring is available in Supaflow CLI 0.9.0 and later. Use the installed CLI's help to confirm `init`, `check`, `test`, `lock`, and `build`. Check for `uv` and a compatible Python interpreter. Local development uses a writable project directory and requires no Supaflow login.

## Scaffold the source

Inspect an existing project's `pyproject.toml` and preserve its template. For a new project, choose `custom-source` for a minimal SDK source, `api-source` for an API adapter, or `sql-source` for a SQL adapter. Use the user's group and source name. For example:

```bash
supaflow connectors init ./orders --template custom-source --name ORDERS --group com.example --display-name "Orders" --connector-version 0.1.0.dev1
supaflow connectors check --project ./orders
supaflow connectors test --project ./orders
```

For an offline build, add `--offline` to `init`, `check`, `test`, `lock`, `manifest generate` and `build`. Use existing cached dependencies. If init reports `LOCK_FAILED`, inspect the error, writable project and temporary directories, and active cache (`uv cache dir`). An empty `UV_CACHE_DIR` hides cached packages. If the cache must be inside scratch, use a writable copy of the relevant populated cache. Retry in a fresh target after correcting the cause. If a required dependency is missing, identify it where possible and ask before downloading on an offline run. Let the CLI generate project locks.

## Python SDK source contract

For `custom-source`, keep the generated `BaseConnector` subclass and its `ConnectorDefinition`. Declare user settings with `ConnectorProperty`. Return `SchemaResult` with the discoverable objects and fields. In `read(request)`, validate the selected object, stream records through `request.record_emitter.emit(record)`, then call `complete()` once and use its `records_emitted` for `ReadStatistics.records_read`. Keep the source-only unsupported stage behavior. For API and SQL templates, implement the generated adapter hooks and let their runtime perform emission.

## Implement and verify

1. Run the generated fixture tests before editing. Implement configuration, schema discovery, and reads in the generated Python source and adapter methods. Keep credentials out of fixtures and logs.
2. Use the generated test harness to check invalid configuration, repeat schema discovery, and verify object names, fields, types, and primary keys. Test field selection, pagination, and incremental state where the source supports them. Compare records against the expected values and counts.
3. When the user specifies a minimum agent version, set `min_platform_version` on the generated Python connector definition (for example, `min_platform_version="1.0.73"`). Edit the definition that generates the manifest, never the generated YAML. After definition changes run `supaflow connectors manifest generate --project ./orders`. After intentional dependency changes run `supaflow connectors lock --project ./orders`. Run check and test again, then `supaflow connectors build --project ./orders --json`.
4. Compare `connector.min_platform_version` in both the generated manifest and the built artifact’s `connector.yaml` with the requested minimum. Stop on any mismatch and correct the Python definition before accepting or deploying the artifact.
5. Use the returned `artifactDir` and its `connector.lock` to locate and verify the wheel. For an end-to-end local check, load the built wheel in a separate environment outside the source tree, run discovery and read, and compare the actual rows to the fixture. Report the CLI version, tests run, artifact path, and observed results.

This workflow ends at the local artifact. Registration, deployment, and live account operations require a separate request.
