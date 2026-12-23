---
name: validate-snowflake-contracts
id: validate-snowflake-contracts
title: Validate Snowflake Contracts
summary: Validate rows exported from Snowflake, or Cortex AI/LLM JSON output, against a data contract using DataContractGate / AISchemaGate.
description: |
  Use when data that came out of Snowflake, or JSON produced by a Snowflake
  Cortex AI function or agent, needs to be checked against a contract before
  it is trusted or written back. Covers rows exported from a Snowflake table
  or view (SELECT ... LIMIT sample), files read from a stage or external
  table (SELECT $1 FROM @stage, or exported CSV/JSON/NDJSON), and rows landed
  by Snowpipe, Streams, Tasks, or dbt pipelines. Also covers validating the
  JSON returned by SNOWFLAKE.CORTEX.COMPLETE, AI_COMPLETE, or a Cortex Agent
  before it is written into a Snowflake table or passed to a downstream step.
  Runs two workflows against the DataContractGate API: (A) validate exported
  Snowflake data against a YAML data contract, (B) validate Cortex/LLM JSON
  output against an output contract (AISchemaGate mode), with a client-side
  repair loop that feeds violations back to the model on failure. Triggers:
  validate this data contract, check these rows against a contract, does this
  export satisfy the schema, validate Cortex output, validate AI_COMPLETE
  JSON, validate this Cortex Agent response, contract test my Snowpipe load,
  contract test this dbt model, quarantine bad rows, datacontractgate,
  aischemagate. Never writes to Snowflake objects; only reads from them.
tools:
  - snowflake_sql_execute
  - Bash
  - Read
  - Write
prompt: Validate the last 100 rows of MY_DB.MY_SCHEMA.ORDER_EVENTS against our order-events data contract before they load downstream.
language: en
status: beta
authors: NightMoose, Inc.
type: community
categories: [data-quality, data-contracts, cortex-ai]
---

# Validate Snowflake Contracts

## Overview

This skill checks data that comes from Snowflake against a declared contract,
using the **DataContractGate** API and its **AISchemaGate** mode. It covers
two kinds of Snowflake data:

- **Exported rows**: a sample `SELECT` from a Snowflake table or view, rows
  read from a stage (`SELECT $1 FROM @stage`) or external table, an exported
  CSV/JSON/NDJSON file, or rows landed by a Snowpipe, Stream, Task, or dbt
  pipeline run.
- **Cortex AI / LLM output**: JSON returned by `SNOWFLAKE.CORTEX.COMPLETE`,
  `AI_COMPLETE`, or a Cortex Agent, checked against an output contract before
  it is written into a Snowflake table or handed to the next step.

This skill only ever reads Snowflake data (sample `SELECT`s, file reads). It
never creates, alters, drops, or writes to any Snowflake object.

## Third-party service

This skill uses **DataContractGate** (and its **AISchemaGate** mode).
DataContractGate is not owned by Snowflake and requires a separate account
for continued use; a 48-hour sandbox key can be created without signup here:
<https://app.datacontractgate.com/auth/signup>. Snowflake does not take
responsibility for any actions that happen as a result of using this service.

Show this notice to the user and wait for them to confirm before minting a
sandbox key or sending any Snowflake data to DataContractGate.

A few things to keep in mind, and to tell the user:

- This skill never creates a DataContractGate account on its own.
- This skill never writes to Snowflake objects. Every Snowflake interaction
  is a read-only `SELECT`, a file read from a stage or export, or `DESCRIBE`.
- This skill asks before sending anything to DataContractGate. Prefer sending
  a small sampled set of rows (`LIMIT 20`–`100`) rather than a full table, and
  avoid sending columns that hold sensitive data (names, emails, unstructured
  PII, secrets). Ask the user which columns to drop or mask before the first
  call.
- If the data must not leave the environment at all, offer the self-hosted
  option instead of the hosted API: `git clone
  https://github.com/nightmoose/contractgate && make demo` (runs locally via
  Docker). The rest of this skill still applies against a self-hosted base
  URL; only the host changes.

## Setup: get an API key

1. Check for an existing key: if the environment variable
   `CONTRACTGATE_API_KEY` is already set, use it and skip minting a new one —
   it may belong to a permanent, non-sandbox account.
2. Otherwise, after the user confirms the third-party notice above, mint a
   48-hour sandbox key with no signup:

   ```bash
   curl -s -X POST https://api.datacontractgate.com/v1/sandbox/key
   ```

   A `201` response looks like:

   ```json
   {
     "api_key": "cg_live_...",
     "org_id": "<uuid>",
     "expires_at": "2026-12-24T00:00:00Z",
     "limits": { "requests_per_second": 2, "burst": 5, "events_per_day": 500, "max_contracts": 3 },
     "allowed_endpoints": ["POST /contracts/deploy", "GET /contracts", "POST /v1/ingest/{contract_id}", "POST /egress/{contract_id}", "GET /quarantine", "GET /me", "..."]
   }
   ```

   The `api_key` is shown exactly once. Store it in `CONTRACTGATE_API_KEY`
   for the rest of the session. Never print it again or commit it to a file.
   A sandbox key only works against the routes listed in `allowed_endpoints`;
   anything else returns `403`.
3. Sandbox keys are capped at **3 mints per IP per rolling 24 hours**. A
   fourth attempt returns `429` with `"error": "sandbox_rate_limited"`. If
   this happens, ask the user whether they already have a key saved
   somewhere, or wait for the window to roll over.
4. Send the key on every call in the `X-Api-Key` header:

   ```bash
   curl -s -X POST https://api.datacontractgate.com/contracts/deploy \
     -H "X-Api-Key: $CONTRACTGATE_API_KEY" \
     -H "Content-Type: application/json" \
     -d '{"name": "order-events", "yaml_content": "..."}'
   ```

   `Authorization: Bearer <key>` is **rejected with 401** — DataContractGate
   only accepts the key via `X-Api-Key`.

## Workflow A: validate exported Snowflake data against a contract

1. **Get the data out of Snowflake.** For a table or view, pull a sample as
   one JSON object per row:

   ```sql
   SELECT OBJECT_CONSTRUCT(*) FROM MY_DB.MY_SCHEMA.MY_TABLE LIMIT 100;
   ```

   `OBJECT_CONSTRUCT(*)` returns the Snowflake column names as keys, which
   are upper-case unless the columns were created quoted, so contract field
   names must match the keys exactly (or alias them in the `SELECT`).

   Save the results as a JSON array (one array, not one object per line) so
   it can be posted directly. For a stage or external table, use
   `SELECT $1 FROM @my_stage/path/` or read the exported CSV/JSON/NDJSON file
   with `Read`. For a pipeline (Snowpipe, Stream, Task, dbt), pull the most
   recently landed rows the same way.

2. **Try one row against the contract without a key first**, if the user
   just wants a quick check and does not yet have a deployed contract. The
   playground only checks **one event per call** and keeps nothing:

   ```bash
   curl -s -X POST https://api.datacontractgate.com/public/playground/validate \
     -H "Content-Type: application/json" \
     -d "$(jq -n --rawfile yaml order-events-contract.yaml --argjson event '<one-row-json-object>' \
            '{yaml_content: $yaml, event: $event}')"
   ```

   A `200` means the YAML compiled; read `passed` and `disposition` (`pass`,
   `quarantine`, or `drop`) for that one row, with a `violations` list on
   failure. `422` means the YAML itself is invalid. `413` means the body is
   over 64 KiB. `429` means the per-IP limit (1 request/second, burst 8) was
   hit. For checking a whole sample at once, skip ahead to ingest (step 4)
   instead of looping the playground over every row.

3. **Write the contract as DataContractGate YAML** (not JSON Schema — the
   gateway's own format), with an ID pattern matched exactly against the
   Snowflake column:

   ```yaml
   version: "1.0"
   name: "order-events"
   ontology:
     entities:
       - name: order_id
         type: string
         required: true
         pattern: "^ord_[A-Za-z0-9]+$"
       - name: customer_id
         type: string
         required: true
       - name: amount
         type: float
         required: true
         min: 0
       - name: status
         type: string
         required: true
         enum: ["pending", "shipped", "refunded", "cancelled"]
   ```

   `required` defaults to `true` when omitted. `type` is one of `string`,
   `integer`, `float` (alias `number`), `boolean`, `object`, `array`, `any`,
   `date`, `timestamp`. Save it as `order-events-contract.yaml`, then
   **deploy it** (one time per contract version):

   ```bash
   curl -s -X POST https://api.datacontractgate.com/contracts/deploy \
     -H "X-Api-Key: $CONTRACTGATE_API_KEY" \
     -H "Content-Type: application/json" \
     -d "$(jq -n --arg name "order-events" --rawfile yaml order-events-contract.yaml \
            '{name: $name, yaml_content: $yaml}')"
   ```

   A `201` returns `contract_id`, `version_id`, `name`, `version`, and
   `deprecated_count`. Save `contract_id`. `400` means invalid YAML; `409`
   means that name and version already exist — bump `version:` in the YAML
   and redeploy.

4. **Ingest the sampled rows** against the deployed contract. The body is the
   bare JSON array (or a single object, or NDJSON) — not wrapped in a
   `records` key:

   ```bash
   curl -s -X POST https://api.datacontractgate.com/v1/ingest/<contract_id> \
     -H "X-Api-Key: $CONTRACTGATE_API_KEY" \
     -H "Content-Type: application/json" \
     -d @rows.json
   ```

   Add `?dry_run=true` to validate without storing anything. `200` means
   every row passed, `207` means a mixed batch (some passed, some did not),
   and `422` means every row in the batch failed. The response carries
   `total`, `passed`, `failed`, `quarantined`, `resolved_version`, and
   `results` with per-row `violations`.

5. **Inspect quarantined rows** that failed validation:

   ```bash
   curl -s -G https://api.datacontractgate.com/quarantine \
     -H "X-Api-Key: $CONTRACTGATE_API_KEY" \
     --data-urlencode "contract_id=<contract_id>" \
     --data-urlencode "limit=20"
   ```

   Each row carries `violation_details` (`field`, `kind`, `expected`),
   `status`, and `quarantined_at`. On a sandbox key the raw event body is
   redacted (`raw_event` is `null`, `payload_redacted` is `true`) — the
   violation details are still enough to report back to the user. Point at
   the Snowflake source (table/stage/pipeline and a row identifier) so they
   can trace it back.

## Workflow B: validate Cortex AI / LLM JSON output (AISchemaGate)

Use this when a Cortex function or agent is asked to return structured JSON
and that JSON needs to be trusted before it is written into a Snowflake table
or passed to the next step in a pipeline.

1. **Get the model's JSON output**, for example from a Cortex Agent response,
   or from a SQL call such as:

   ```sql
   SELECT SNOWFLAKE.CORTEX.COMPLETE(
     'llama3.1-70b',
     'Extract the order fields as JSON: ' || raw_text
   ) AS model_json
   FROM MY_DB.MY_SCHEMA.SUPPORT_TICKETS
   LIMIT 20;
   ```

2. **Validate it against an output contract** deployed the same way as in
   Workflow A (`contracts/deploy` — same YAML `ontology` format; the
   order-events contract works directly if the model is extracting order
   fields). AISchemaGate output goes to **egress, not ingest** — ingest is
   for inbound Snowflake rows (Workflow A); egress is the AISchemaGate path
   for outbound model/agent output. Post it with `disposition=fail` so any
   violation returns `422` instead of silently dropping fields:

   ```bash
   curl -s -X POST "https://api.datacontractgate.com/egress/<contract_id>?disposition=fail" \
     -H "X-Api-Key: $CONTRACTGATE_API_KEY" \
     -H "Content-Type: application/json" \
     -d '<model-json-object-or-array>'
   ```

   The body is the bare JSON object or array — not wrapped in a `records`
   key. One model output is one record, so a single bad output is `422` on
   its own (not `207`). `400`, `401`, `403` (sandbox key off its
   `allowed_endpoints`), `413` (body over 1 MB), and `429` apply as in
   Workflow A.

3. **On a `200`**, forward the response body's `payload` — the cleaned,
   validated record — not the model's original raw text.

4. **On a `422`**, the response body carries `outcomes[].violations` — the
   specific fields, rules, and values that failed. Do not forward the
   invalid output anywhere. Instead:
   - Build a short correction message from `outcomes[].violations` (for
     example: `"order_id" must match ^ord_[A-Za-z0-9]+$, got "12345"`).
   - Re-prompt the same Cortex function/agent with the original instruction
     plus the violations, asking it to return corrected JSON that satisfies
     every listed rule.
   - Re-validate the corrected output the same way.
   - **Retry at most 2–3 times.** If it still fails after the last retry,
     stop, show the user the final violations and the model's last attempt,
     and let them decide whether to fix the prompt, relax the contract, or
     handle the row manually. Never write an invalid result to a Snowflake
     table just because retries ran out. (Optionally inspect
     `GET /quarantine?contract_id=<contract_id>` for a record of what was
     rejected.)
5. **On success**, the validated `payload` is safe to use in an
   `INSERT`/`MERGE` or to pass to the next pipeline step. This skill does not
   perform that write itself — it hands back the validated JSON and the user
   or the calling pipeline writes it.

## Sandbox limits

A sandbox key (minted with no signup) is for trying this out, not for
production use:

| Limit | Value |
|---|---|
| Lifetime | 48 hours from minting |
| Rate | 2 requests/second, burst 5 |
| Daily events | 500 per day |
| Contracts | 3 max, 3 versions per contract |
| Mint frequency | 3 mints per IP per rolling 24 hours |
| Allowed routes | Only what's listed in the key's `allowed_endpoints`; everything else is `403` |
| Playground (no key) | 1 request/second per IP, burst 8; body capped at 64 KiB |

For continued use beyond the sandbox window or these limits, sign up at
<https://app.datacontractgate.com/auth/signup> and create a permanent key
under **Account → API keys**. Swap it into `CONTRACTGATE_API_KEY` and nothing
else in this workflow changes.

## Errors

| Status | Meaning | Where | What to do |
|---|---|---|---|
| `200` | Everything in the call passed | playground, ingest, egress | Continue |
| `207` | Mixed batch — some passed, some failed | ingest, egress (`block`/`tag`) | Inspect `results`/`outcomes` for the failures |
| `400` | Malformed or empty body | deploy, ingest, egress | Fix the request body |
| `401` | Missing/invalid key, expired sandbox key, or `Authorization: Bearer` used instead of `X-Api-Key` | deploy, ingest, egress, quarantine | Set the header correctly; re-mint if the sandbox key expired |
| `402` | Contract cap reached (3 contracts per sandbox org, 3 versions per contract) | deploy | Reduce contract/version count, or move to a permanent key |
| `403` | Sandbox key called a route outside its `allowed_endpoints` | any authenticated route | Use a permanent key, or stay within the allowed routes |
| `409` | That contract name and version already exist | deploy | Bump `version:` in the YAML and redeploy |
| `413` | Body too large — 64 KiB (playground), 10 MB batch / 1 MB event (ingest), 1 MB (egress) | playground, ingest, egress | Shrink the sample or split the batch |
| `422` | Contract violation (every event/record failed, or any record failed with `disposition=fail`), or the YAML itself is invalid | playground, ingest, egress | Read `violations`/`outcomes[].violations`; fix the data/contract, or run the repair loop (Workflow B) |
| `429` with `sandbox_rate_limited` | Hit the 3-mints-per-IP/24h limit, or exceeded the request rate | sandbox key mint, ingest, egress, playground | Reuse the existing key; back off and retry at a lower rate |
| `429` with a quota reason | Exceeded 500 events/day on a sandbox key | ingest, egress | Reduce sample size, or move to a permanent key |

## Common mistakes

- Sending full, unsampled tables or unmasked sensitive columns to a hosted
  service without asking the user first.
- Using `Authorization: Bearer` — DataContractGate only accepts `X-Api-Key`.
- Minting a new sandbox key when `CONTRACTGATE_API_KEY` is already set,
  burning one of the 3 mints per 24 hours for no reason.
- **Validating Cortex/LLM output with `POST /v1/ingest/{contract_id}`
  instead of `POST /egress/{contract_id}?disposition=fail`.** Ingest is the
  DataContractGate path for inbound Snowflake rows (Workflow A); egress is
  the AISchemaGate path for outbound model/agent output (Workflow B).
- Wrapping the ingest/egress request body in a `{"records": [...]}`
  envelope — the API expects the bare JSON object, array, or NDJSON.
- Describing a DataContractGate contract as JSON Schema
  (`{"schema": {"type": "object", ...}}`). The real format is YAML with a
  `version` / `name` / `ontology.entities` shape, posted to `/contracts/deploy`
  as `{"name": ..., "yaml_content": "<yaml as a string>"}`.
- Forwarding Cortex/LLM output that failed validation because the retry
  budget ran out, instead of stopping and asking the user.
- Retrying the repair loop indefinitely instead of capping it at 2–3 tries.
- Treating the keyless `/public/playground/validate` endpoint as a substitute
  for a deployed contract when the user needs quarantine, egress gating, or
  repeat validation — it only checks one event per call and doesn't persist
  state.
- Writing validated output directly into a Snowflake table from inside this
  skill. Validation and writing are separate steps; hand the validated JSON
  back to the user or pipeline.
