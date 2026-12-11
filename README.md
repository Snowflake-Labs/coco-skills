# Snowflake CoCo Skills

This is a curated collection of [Agent Skills](https://agentskills.io) for [Cortex Code](https://www.snowflake.com/en/product/features/cortex-code/) ("CoCo") — Snowflake's coding agent for building with AI faster.

Each skill is a folder containing a `SKILL.md` that teaches CoCo a workflow, coding standard, or domain-specific best practice. CoCo already ships with 50+ [bundled skills](https://docs.snowflake.com/en/user-guide/cortex-code/bundled-skills) (run `/skill` to browse). The skills here extend that catalog with workflows contributed by Data Superheroes, Snowflake employees, and partners.

- [Install these skills](#install-these-skills)
- [What belongs in this repo](#what-belongs-in-this-repo)
- [Skill catalog](#skill-catalog)
- [Plugins](#plugins)
- [Authoring a skill](#authoring-a-skill)
- [Repo structure](#repo-structure)
- [Troubleshooting](#troubleshooting)
- [Disclaimer](#disclaimer)

---

## Install these skills

Open CoCo and ask:

```
Install the skills from https://github.com/Snowflake-Labs/coco-skills
```

CoCo will clone, cache, and register every skill in this repo. To pull updates later:

```
Sync my skills
```

To install a single skill rather than the whole repo:

```
Install the skill at https://github.com/Snowflake-Labs/coco-skills/tree/main/skills/<skill-name>
```

Once installed, invoke a skill by typing `$<skill-name>` followed by your prompt. Run `/skill list` to see what's loaded, or `$$` to verify the active session's skill set.

> **Snowflake connection required.** Most skills here run SQL or call Cortex services. Set your active connection with `cortex connections set <name>` before invoking.

---

## What belongs in this repo

This repo is for skills that make the most of CoCo, Snowflake, and the open source projects Snowflake invests in. We look for skills that:

- **Use Snowflake or CoCo directly.** Examples: working with Snowflake features, connecting or migrating data to Snowflake, or supporting Snowflake-backed OSS such as Streamlit, TruLens, and Apache Ossie. General-purpose skills (video editing, social posts, and the like) belong elsewhere, even if they're useful.
- **Produce a tangible outcome.** A migration, a generated model, a configured integration. Readiness checks and "grading" skills are only accepted case by case, because they are open to interpretation.
- **Work without hand-holding.** A user should be able to use the result without contacting Snowflake. Some skills need admin privileges; that's fine, but say so up front.
- **Are honest about third-party services.** If a skill connects to a non-Snowflake service, it must tell the user they need an account with that service and ask before continuing.

We do not distribute skills in legally classified high-risk or high-impact categories on Snowflake's behalf: healthcare or medical/biological data, profiling or social scoring of individuals (including most HR, payroll, and recruiting use cases, and military or law enforcement use), biometric data processing, and automated security checking or exploitation of code. The full criteria are in [CONTRIBUTING.md](CONTRIBUTING.md#what-we-accept).

---

## Skill catalog

### Snowflake docs & learning


| Skill                                         | What it does                                                                                                     |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| [`snowflake-docs`](skills/snowflake-docs)     | Answer any Snowflake question by searching official docs via the Cortex Knowledge Extension.                     |
| [`migrate-snowsql`](skills/migrate-snowsql) | States the migration in the host plan, then rewrites in place only after that plan is approved. Writes migration-plan.md only when the host has no plan mode. |
| [`quickstart-guide`](skills/quickstart-guide) | Paste a [Snowflake Quickstart](https://quickstarts.snowflake.com) URL and get a guided, interactive walkthrough. |


### Analytics & semantic modeling


| Skill                                                     | What it does                                                                                                                                             |
| --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`semantic-view-patterns`](skills/semantic-view-patterns) | Apply 25 production-tested Semantic View patterns covering joins, metrics, dimensions, and access policies.                                              |
| [`ontology-stack-builder`](skills/ontology-stack-builder) | Build a 5-layer Ontology-on-Snowflake stack (physical → metadata → abstract views → semantic views → Cortex Agent) from a relational schema or OWL file. |


### Data engineering & integration


| Skill                                                           | What it does                                                                                                 |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| [`snowpipe-bcdr`](skills/snowpipe-bcdr)                         | Snowpipe disaster-recovery patterns for Azure ADLS Gen2 — failover, failback, and catchup.                   |
| [`openflow-spcs-privatelink`](skills/openflow-spcs-privatelink) | Set up AWS PrivateLink between OpenFlow on SPCS and private sources like RDS or on-prem databases.           |
| [`manage-zerocopy-sapbdc`](skills/manage-zerocopy-sapbdc)       | Manage the SAP Business Data Cloud zero-copy connector lifecycle: create, enroll, consume, publish, analyze. |


### Operations & governance


| Skill                                 | What it does                                                                                                  |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| [`rbac`](skills/rbac)                 | Design Snowflake RBAC hierarchies and access-role patterns.                                                   |
| [`dcr-v1-to-v2`](skills/dcr-v1-to-v2) | Migrate a Data Clean Room from the V1 SAMOOHA Provider/Consumer API to the V2 Collaboration API.              |
| [`check-model-availability`](skills/check-model-availability) | Verify whether a Cortex model is callable in base mode (AI SQL) and in agentic mode (the Cortex Code allow-list), with name-variant fallback. |


### Demos & content


| Skill                           | What it does                                                                                                                                      |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`lab-video`](skills/lab-video) | Make short videos about Snowflake data and apps: figures from SQL with an as-of date, live-filmed Streamlit apps, AI_TRANSCRIBE captions, verified delivery to a stage or Workspace. |


---

## Plugins

Some contributions are **plugins** rather than single skills. A plugin bundles one or more skills together with hooks, subagents, and other components under `plugins/<name>/`, and installs through CoCo's plugin mechanism (not the single-skill install above). See [`plugins/README.md`](plugins/README.md) for the layout and how to add one.

Plugins in this repo:

| Plugin | What it does |
| --- | --- |
| [`supaflow`](plugins/supaflow) | Build and manage ETL pipelines and dbt Core workflows through hosted OAuth MCP; set up the Supaflow Native App for execution in Snowflake. Use local CoCo CLI to build Python source connectors and manage private Docker agents. |
| [`xo`](plugins/xo) | General purpose Data Engineering Harness — automatic cross-session memory and recall, composable workflow stages, and specialised subagents, amongst many other best-practice token-efficient strategies. |
| [`people-hydrator`](plugins/people-hydrator) | Sets up the bundled People skills (headcount, attrition, recruiting, CHRO briefings, offers, org health) on your own HR data: finds HR tables, checks each skill's data connection, tests against golden cases, and hydrates them. **Internal use only: processes PII and does not obfuscate it; see the plugin README before deploying.** |
| [`finance-hydrator`](plugins/finance-hydrator) | Assesses your finance data, recommends Accounting, FinOps, and Strategic Finance skills, and generates a customer-specific Finance plugin. **Internal use only: processes PII and does not obfuscate it; see the plugin README before deploying.** |
| [`sandboxed-shell`](plugins/sandboxed-shell) | Runs the agent's shell commands in an NVIDIA OpenShell sandbox on a copy of the project, not on your machine. CoCo CLI on macOS and Linux. |

---

## Authoring a skill

1. **Start from an existing skill** — pick any skill in `skills/` whose shape matches what you're building (e.g. [`rbac`](skills/rbac) for a router skill, [`dcr-v1-to-v2`](skills/dcr-v1-to-v2) for a multi-step pipeline). Copy its folder and rename to your skill's `name`.
2. **Fill in the frontmatter** — `name`, `title`, `summary`, `description` with triggers, `type` (`community` | `snowflake` | `partner`), and `tools` you'll use.
3. **Write the body** — Overview, Workflow with numbered steps, Common Mistakes. Aim for under ~500 words; move reference material to `references/<topic>.md`, executable helpers to `scripts/`.
4. **Pick a license** — Apache 2.0 for all skills and plugins. The license file lives **inside the skill folder**, not at the repo root.
5. **Test in CoCo** — load your local skill with `Install the skill at <path>` and run a few sessions against representative tasks.
6. **Open a PR** — confirm your skill fits [what we accept](CONTRIBUTING.md#what-we-accept), then follow [CONTRIBUTING.md](CONTRIBUTING.md) for the review checklist.

---

## Repo structure

```
skills/
  your-skill-name/
    SKILL.md                   # required
    LICENSE                    # required (Apache 2.0)
    references/                # optional — additional docs loaded on demand
      patterns.md
    scripts/                   # optional — executable helpers (Python, bash)
      validate.py
    assets/                    # optional — templates, fixtures, sample data
      example.csv
```

`references/` and `scripts/` are first-class. Use them to keep `SKILL.md` focused on the workflow itself; CoCo loads supporting files only when the workflow points at them.

---

## Troubleshooting


| Problem                                           | Fix                                                                                                                        |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `/skill list` doesn't show a skill from this repo | Re-run the install prompt above, then run `/skill sync`.                                                                   |
| Skill triggers in unexpected sessions             | Tighten the `description` field — keep triggers specific, list "Do NOT use for…" cases for adjacent skills.                |
| Skill never triggers                              | Trigger keywords may be too narrow or too generic. Add concrete user phrases the skill should respond to.                  |
| Name collision with a bundled skill               | A repo skill silently shadows a bundled skill of the same name. Run `/skill list` to spot duplicates and rename if needed. |
| SQL fails immediately                             | Most skills need an active Snowflake connection. Run `cortex connections list` and `cortex connections set <name>`.        |


For deeper debugging, read [`docs.snowflake.com/.../cortex-code/extensibility`](https://docs.snowflake.com/en/user-guide/cortex-code/extensibility#label-extensibility-skills).

---

## Disclaimer

These skills are contributed by the community for educational and reference use. Snowflake reviews PRs before merging but cannot guarantee correctness, completeness, or security. Review each skill's `SKILL.md`, `LICENSE`, and any bundled `scripts/` before loading — especially skills that execute SQL, modify Snowflake objects, or call external services.

Snowflake reserves the right to remove skills that violate our [contribution guidelines](CONTRIBUTING.md) or [terms of use](https://www.snowflake.com/legal/).
