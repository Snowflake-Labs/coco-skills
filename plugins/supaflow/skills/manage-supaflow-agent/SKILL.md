---
name: "manage-supaflow-agent"
id: "manage-supaflow-agent"
title: "Manage a Private Docker Agent"
summary: "Inspect and manage a private Docker agent or deploy a built Python connector on its Docker host."
description: "Use when enrolling, inspecting, upgrading, starting or stopping a Supaflow agent, reading its logs, or deploying a built connector to a private Docker agent. Requires local CoCo CLI on the Docker host. Triggers: upgrade an agent, check agent health, deploy a connector."
tools: ["bash"]
prompt: "Inspect my private Docker agent and report readiness."
language: "en"
status: "Published"
author: "Supaflow LLC"
authors: ["Supaflow LLC"]
type: "community"
categories: ["Data Engineering", "ETL"]
---

# Manage a private agent with the CLI

Run this workflow only in local CoCo CLI with a shell on the intended host. In Snowsight or a managed cloud session, stop before probing the CLI, filesystem, or Docker. Do not search the workspace or Snowflake agent catalog to identify the host. Give the local CLI handoff and continue independent hosted requests through Supaflow MCP. For Snowflake Native App agent setup use `setup-supaflow-native-app`. Local Docker deployment cannot install a custom wheel into SPCS.

Build and test a Python wheel using the [connector skill](../build-supaflow-connector/SKILL.md). A running compatible agent is needed when deploying that artifact for pipeline execution.

Identify the intended machine and named container. Check shell access on that host, run `supaflow agent --help`, and verify Docker daemon access with `docker info` (report readiness only). Run these probes directly in the intended host shell before invoking agent, scaffold, filesystem or account tools. A device link, VM shell or separately installed MCP bridge cannot substitute for the host shell. If a probe fails, stop local operations immediately, including retries through other integrations. If local execution, the CLI, or Docker is unavailable, explain the missing capability and give the commands for the intended host. Continue independent hosted requests through the connected app. Hosted MCP cannot run these commands.

## Enroll and manage

Replace NAME with the target container. Inspect `supaflow agent status --name NAME` first. Reuse a compatible running agent. For enrollment check `supaflow auth status` and the intended workspace. A new enrollment requires administrator access. Keep bootstrap output and credentials private.

| Requested operation | Command and effect |
|---|---|
| Start or resume | `supaflow agent start --name NAME --no-approve`. The first start enrolls an agent. Reusing the name and volume preserves its identity. |
| Activate routing | Approve the enrolled agent in Settings → Agents, or use `--approve` at enrollment when the user explicitly authorizes receiving tenant jobs. |
| Diagnose | Inspect status and `supaflow agent logs --name NAME --tail 50`. Redact credentials when summarizing diagnostics. |
| Upgrade | Confirm the target and interruption, then run `supaflow agent upgrade --name NAME`. Verify status and identity afterward. |
| Stop | `supaflow agent stop --name NAME` preserves the identity for resume. |
| Remove | Obtain explicit confirmation for the named container, then run `supaflow agent remove --name NAME --yes` from the non-interactive shell. Add `--purge` only when deletion of the identity volume is explicitly requested. |

## Deploy a Python connector

Use the whole artifact directory returned by the build. Verify that the artifact declares the user-requested minimum, if specified. On a mismatch, return to the Python definition, regenerate and rebuild. Read the build version from the running agent’s JAR in the named container:

```bash
docker exec NAME python3 -c 'from zipfile import ZipFile; print(ZipFile("/app/app.jar").read("META-INF/maven/io.supaflow/supaflow-agent/pom.properties").decode())'
```

Compare its `version=` value with `connector.min_platform_version` in the built `connector.yaml`. The test channel compares the numeric version after removing the trailing `-SNAPSHOT`. If the container, JAR metadata or version is unavailable, stop and report the missing build evidence; never infer compatibility from an image tag. Local deployment also checks the minimum against the agent’s accepted catalog state. A healthy heartbeat and a matching Python SDK version do not establish platform compatibility. If the agent is below the minimum, report both versions and request a compatible image before deploying. Preserve the artifact’s declared minimum. On a compatible running agent, run `supaflow connectors dev deploy --artifact ARTIFACT_DIR --name NAME`. If the agent lacks the exact locked runtime wheels, supply their directory with `--runtime-wheels WHEEL_DIR`. Use the filenames and SHA-256 values in `runtime.lock` to verify those wheels. If the agent reports a signed catalog or acceptance-state error, have the operator verify provisioning for the image’s trust channel before retrying. Report the target and result.

For tenant pipeline execution a new connector version also needs registration. When requested, verify the CLI workspace, reserve the project's group if necessary with `supaflow connectors group register GROUP`, register with `supaflow connectors dev register --artifact ARTIFACT_DIR`, and verify with `supaflow connectors dev status VERSION_ID --artifact ARTIFACT_DIR`. Deployment copies local files and registration records the version for the organization. For a requested live test, use the authorized source and destination, verify each eligible agent has the artifact, then check terminal job status and actual destination rows.
