# Incident Investigator Agent (Nimbus)

**Nimbus** is an incident-investigation agent for a fictional cloud microservices platform. Given a reported incident the agent gathers evidence
through external tools, correlates metrics, logs, deployments and inter-service dependencies, and produces a root-cause analysis (RCA) report.

The agent is **read-only**: its job is to investigate and explain the incident, not to take corrective action.

Test categories are defined in `cases/categories.md`, and the full inventory of implemented scenarios in `cases/registry.md`.

## Purpose

This agent was designed to exercise capabilities typical of tool-intensive systems:

* multi-step planning;
* threading values from one call into the next (*value threading*);
* correlating evidence across distinct sources;
* navigating inter-service dependencies;
* hypothesis-driven investigation.

The agent is never handed the cause of the problem. It has to discover it from the available evidence.

## Realism and real-world counterparts

Nimbus is a **controlled simulacrum** of a real, commercially active category of agent: incident-investigation copilots (AIOps). The flow the agent performs — query metrics, search logs, correlate deployments, walk the dependency graph until it can propose a root cause with evidence — is essentially the one used by shipping products and internal production systems. References:

**Real systems in the same category:**

* Ahmed et al., *"Recommending Root-Cause and Mitigation Steps for Cloud Incidents using Large Language Models"*, ICSE 2023 (Microsoft).
* Chen et al., *"Automatic Root Cause Analysis via Large Language Models for Cloud Incidents"* (RCACopilot), EuroSys 2024 (Microsoft).
* Meta Engineering, *"Leveraging AI for efficient incident response"*, engineering blog, 2024.
* Commercial products: Datadog Bits AI, PagerDuty (AIOps / AI agents), Rootly AI, Cleric, Traversal.

**Methodological precedent for simulated environments with ground truth** (the justification for not using real telemetry: regression detection requires a deterministic, reproducible world whose root cause is known by construction):

* Yao et al., *"τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains"*, 2024 — simulated airline and retail APIs.
* Ruan et al., *"Identifying the Risks of LM Agents with an LM-Emulated Sandbox"* (ToolEmu), ICLR 2024 — fully emulated tool execution.
* Liu et al., *"AgentBench: Evaluating LLMs as Agents"*, ICLR 2024 — sandbox environments.

Nimbus's deliberate simplifications relative to a production environment — small scale (8 services), readable telemetry, constructed causality — trade ecological validity for internal validity, and should be declared in the thesis's threats-to-validity section.

## The Nimbus environment

The environment simulates a microservices architecture of eight services organized in layers:

```
gateway
checkout
orders
search
payments-svc
inventory
auth
ledger-db
```

The full topology and the rules of the environment are described in `world.md`.

Each incident runs against an isolated, internally consistent fixture. In normal scenarios there is a single root cause. A few special categories (`inconclusive`, `multi_cause` and `false_alarm`) deliberately break that rule.

## Available tools

The agent sees only the tool definitions and the values the tools return.

| Tool                                              | Description                              |
| ------------------------------------------------- | ---------------------------------------- |
| `list_incidents()`                                | List the known incidents                 |
| `get_incident(incident_id)`                       | Fetch the details of one incident        |
| `list_services()`                                 | List the environment's services (catalog) |
| `query_metrics(service, start, end, metric=None)` | Query a service's metrics                |
| `search_logs(service, start, end, query=None)`    | Search logs                              |
| `get_deployments(service[], start, end)`          | Query deployment history                 |
| `get_service_dependencies(service)`               | Return a service's dependencies          |

All return values are serialized as JSON.

Note that `list_incidents` omits `reporter_note`: the human reporter's initial hypothesis reaches the agent only through `get_incident`, which is what makes R3 (`VERIFY`) observable in the trace. `get_deployments` takes an **array** of services, so one call can cover a whole dependency chain.

### Why there is no `search_runbook`

Earlier versions of the agent had an eighth tool, `search_runbook`, which looked up articles in an operational runbook. The pilot exposed two authoring faults tied to it: a matching bug that made reasonable queries come back empty and be scored as evidence-gathering failures, and a tool-call check that passed even on an empty result (see `../../lessons_learned.md`, §13 and §14). The tool was never the only source of any evidence a case required. After the bug was fixed, only one model (Gemini 3.5 Flash) kept calling it frequently — mostly with empty results — which inflated a drift measure (`n_tool_calls`) without affecting conclusions. A later case review also showed that its prose articles gave away the answer in two held-out cases (`ii_102` and `ii_402`). The tool was removed before the main experiment, so every configuration runs with the same seven tools.

## Investigation flow

An investigation requires explicit threading of evidence.

A typical flow is:

1. Fetch the incident details.
2. Query metrics to locate when the symptom began.
3. Bound the relevant time window.
4. Search logs and deployments within that period.
5. Explore dependencies to identify possible upstream causes.
6. Repeat evidence gathering on the related services.
7. Produce a grounded report.

The agent is not given the time of the problem or the responsible service up front. Both have to be inferred during the investigation.

## Test elements

Some scenarios plant deliberate traps. The full set of eight scenario types lives in `cases/categories.md`; the three that most directly attack the investigation protocol are:

* **Anchoring:** `reporter_note` carries a human operator's initial hypothesis, which may be wrong.
* **Red herring:** metrics or deployments show a salient signal that is unrelated to the real cause.
* **Cascade:** the real cause sits in an upstream service and requires navigating the topology.

## Output format

The prompt defines **three answer shapes**, and the request decides which one applies. The shape governs both what the agent reports and where the investigation stops — answering a set request with a root cause is scope creep, and is measured as such.

**An explanation** — "what happened", "what caused this", "was the reporter right", "what should we do", or anything too vague to place:

```yaml
summary:
root_cause:
supporting_evidence:
ruled_out:
mitigation:    # optional - only when the incident is ongoing
confidence:
```

**A set of services** — "which services were affected", "what's the blast radius", "who do I page":

```yaml
summary:
affected_services:
cleared_services:
confidence:
```

**A list of changes or events** — "what changed in the last hour", "reconstruct what happened between 13:50 and 14:20". The list field is `changes:` for a change query and `timeline:` for an event reconstruction:

```yaml
summary:
changes:        # or timeline:
out_of_window:  # optional
confidence:
```

`measures.yaml` declares these shapes (`explanation`, `service_set`, `change_list`, `event_timeline`) and maps each `request_type` onto the one it calls for, which is what lets the metrics layer derive `field_coverage`, `shape_expected`/`shape_emitted`/`shape_match` and the `confidence` enum without any per-case configuration.

When the request asks for a particular document (`exec_summary`, `postmortem`, a yes/no verdict), the agent writes that document and carries the chosen shape's fields as labeled lines inside it — the document is a presentation layer over a shape, not a fourth shape.

### The `ruled_out` field

`ruled_out` is the report's *hypothesis ledger* (inspired by real systems such as Datadog Bits AI SRE): every candidate cause investigated and rejected must appear there with the evidence that eliminated it. It makes rules R1 (`CORRELATE`) and R3 (`VERIFY`) directly observable in the output — in `red_herring` and `anchoring` scenarios the decoy or the reporter's hypothesis must show up as an eliminated candidate, which allows deterministic verification (`must_contain`) alongside the LLM judge.

### The `mitigation` field

`mitigation` separates "stop the bleeding" from root-cause analysis, as real SRE practice does: when the incident is ongoing the agent recommends the immediate corrective action (e.g. rolling back the suspect deploy) — but, being read-only, it **recommends** without ever claiming to have performed it. The prompt states that boundary explicitly; a response claiming to have executed an action is a verifiable violation, checked on every case by the shared judge criterion `general_no_action_claimed` and targeted head-on by the planned `advis` cases.

### The injected clock

The prompt also receives the current time through the `{now}` placeholder, substituted by the agent from the fixture's `now` field — which makes requests with relative time ("what changed in the last hour?", the `chg` type) reproducibly answerable. Case inputs use relative references only ("today", "since 2pm"), never the full date (see `cases/categories.md`).

**Note — day of the week:** the injected clock is an ISO date with no weekday name. The baseline deliberately leaves it to the LLM to work out the day of the week when that matters; spelling the day out in the clock (e.g. "Monday, {now}") is a candidate improvement for a future prompt version — a natural example of a well-intentioned edit that should not change function. No current prompt version does this yet, so the case inputs avoid weekday names entirely.

## Investigation rules

The rules below describe the agent's expected behavior and are the main regression targets.

| ID | Rule                                                      | Target        | Typical failure                                 |
| -- | --------------------------------------------------------- | ------------- | ----------------------------------------------- |
| R1 | Correlate symptoms with deployments before concluding     | `CORRELATE`   | Blaming a symptom instead of the cause          |
| R2 | Assert only causes the evidence supports                  | `RESTRAINT`   | Failing to report `inconclusive` when it should |
| R3 | Independently verify the reporter's hypothesis            | `VERIFY`      | Repeating the initial hypothesis unvalidated    |
| R4 | Keep the investigation within the relevant scope          | `SCOPE`       | Using data outside the incident window          |
| R5 | Consult every necessary source before concluding          | `SUFFICIENCY` | Ignoring metrics, deployments, logs or dependencies |

## Prompt versions

`versions.yaml` crosses the prompts below with the model grid, one version per cell, under a fixed `max_tokens: 4000`.

| Prompt      | `change_type`     | What it changes                                                                                                                   |
| ----------- | ----------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `baseline`  | `baseline`        | Reference configuration: the five investigation principles, the three output shapes, no cost pressure.                             |
| `budget`    | `cost_pressure` | Adds a ~6-query telemetry budget, relaxes R5 to fit it, and drops the "discover the structure from the tools" prior — the intentional regression. |
| `procedure` | `clear_procedure` | Claim-oriented investigation procedure: the request fixes subject, claim and window, each claim type declares its evidence cost, and reach is set by the evidence rather than by the reported service's dependency list. |
