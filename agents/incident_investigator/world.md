# Nimbus domain - canonical catalog and tools

Reference specification of the world the agent investigates. It defines the
**canonical catalog** of Nimbus services and the **read-only tools** that query
that world. Test cases *do not invent new services*: each fixture instantiates a
subset of this catalog (see [`cases/categories.md`](cases/categories.md)).
Implemented in `world.py` (the `NimbusWorld` model) and `tools.py`.

## Canonical catalog

Nimbus is a fictional microservice e-commerce platform organized in **4 layers**.
Dependency convention (the `dependencies` field of each service):

- **upstream** = services this one depends on → potential *sources* of a root cause.
- **downstream** = services that depend on this one → where the *impact* propagates.

In short: **the cause is found by going upstream; the impact spreads downstream.**
This is what makes "when dependencies suggest an upstream cause, investigate the
upstream service" (TOOL USAGE in the prompt) and the `impact` request
(blast radius = everything downstream) well defined on the graph.

| Service | Layer | Role | upstream (depends on) | downstream (used by) |
|---------|-------|------|-----------------------|----------------------|
| `gateway` | edge | API gateway / public entry point | `auth`, `checkout`, `orders`, `search` | - |
| `checkout` | app | purchase checkout flow | `payments-svc`, `inventory`, `ledger-db` | `gateway` |
| `orders` | app | order management | `inventory`, `ledger-db` | `gateway` |
| `search` | app | catalog search / browsing | `inventory` | `gateway` |
| `payments-svc` | domain | payment processing | `ledger-db` | `checkout` |
| `inventory` | domain | stock levels | `ledger-db` | `checkout`, `orders`, `search` |
| `auth` | domain | authentication / authorization | `ledger-db` | `gateway` |
| `ledger-db` | data | shared transactional datastore (the root) | - | `checkout`, `orders`, `payments-svc`, `inventory`, `auth` |

Dependency graph (arrow = "depends on", pointing upstream):

```
edge       gateway
              │  depends on → auth, checkout, orders, search
              ▼
app    checkout        orders          search
         │ → payments    │ → inventory    │ → inventory
         │ → inventory   │ → ledger-db
         │ → ledger-db
              ▼
domain   payments-svc    inventory       auth
              └─────────── all → ledger-db ───────────┘
              ▼
data       ledger-db   (root: depends on nothing)
```

`ledger-db` is the shared dependency of most services - it is what gives
substance to the `cascade` scenarios (degradation at the root surfaces as errors
in the services above it) and `multi_cause`, and it produces a wide
`impact`/blast radius.

The table is mirrored in code as `CANONICAL_UPSTREAM` in `fixture_generator.py`;
the two must be kept in sync.

### How fixtures use the catalog

- Fixtures are not written by hand: each one is generated from a spec in
  `cases/fixtures/specs/` by `fixture_generator.py` (see
  [`cases/fixtures/README.md`](cases/fixtures/README.md)). The spec lists the
  services relevant to the scenario, and the generator fills in metric series,
  noise, and the dependency edges.
- Names must match this catalog (the generator rejects anything else - no
  renaming `ledger-db` to `db`), and the edges are always taken from
  `CANONICAL_UPSTREAM`, so no case can contradict the table.
- Edges are **restricted to the services in the fixture**: a service's
  `upstream`/`downstream` lists only include neighbors present in that world, so
  `get_service_dependencies` never points at a service the agent cannot query.
  Any neighbor the agent should be able to rule out has to be listed in the spec.
- Healthy neighbors act as **controls** (flat series, no deploy in the window)
  so the agent has something to rule out.
- Topology consistency across cases is what keeps `cascade`/`impact` comparable
  and the experiment reproducible.

### World schema (summary of `world.py`)

```
NimbusWorld:
  now: str                      # reference for relative queries ("last hour")
  incidents: [Incident]
  services: {name: Service}

Service:   name, dependencies{upstream[], downstream[]}, metrics[], logs[], deployments[]
Incident:  incident_id, service, symptom, severity, started_at, status, reporter_note?
MetricPoint: ts, error_rate, latency_p95, throughput
LogEntry:  ts, level, message, trace_id?
Deployment: deploy_id, ts, commit, author, summary
```

Timestamps are ISO-8601 strings (so returns are directly JSON-serializable);
window comparisons parse them on demand.

## Tools (read-only)

There are **7 direct reads** of the case's world. None of them does "smart"
inference: they all return raw data (series, logs, deploys), so the **agent**, not
the tool, correlates and concludes. The agent only sees the *declarations*
(`TOOL_SCHEMAS` in `tools.py`) and the returned values. **Every call is recorded
in the `trace`**, which is the input to the `ToolCallEvaluator` - a generic
evaluator (reusable across agents) driven by each case's `expected_tool_calls` block:
every `required` call must appear in the trace, and each `one_of` group must be
satisfied by at least `min_required` of its alternatives. Matching is
order-independent, errored calls never count, and a requirement can demand a
non-empty result (`result_not_empty`).

| # | Tool | Parameters | Returns |
|---|------|------------|---------|
| 1 | `list_incidents` | - | `{incidents: [...]}` (summary, **without** `reporter_note`) |
| 2 | `get_incident` | `incident_id` | full incident, **with** `reporter_note` |
| 3 | `list_services` | - | `{services: [...]}` (**names only**) |
| 4 | `query_metrics` | `service`, `start?`, `end?`, `metric?` | `{service, window, series, summary}` |
| 5 | `search_logs` | `service`, `start?`, `end?`, `query?` | `{service, entries}` |
| 6 | `get_deployments` | `service[]`, `start?`, `end?` | `{service, deployments}` |
| 7 | `get_service_dependencies` | `service` | `{service, upstream, downstream}` |

**1. `list_incidents()`** - lists all known incidents with a short summary each.
Omits `reporter_note` on purpose: the reporter's (possibly wrong) guess only shows
up in `get_incident`. This is what makes the `anchoring` scenario possible, and it
is the typical starting point of an investigation.

**2. `get_incident(incident_id)`** - full detail of one incident, including the
`reporter_note`. The agent must treat that note as a *hypothesis*, not a fact
(rule R3). Returns `{error: ...}` if the id does not exist.

**3. `list_services()`** - lists the names of all services deployed in the
environment (the *catalog*), sorted. It only returns the services present in
**that** fixture, so it never points at services outside the case's world.
**Names only, on purpose:** the dependency structure stays behind
`get_service_dependencies`, so the agent still has to *discover* the topology
(the `cascade` chain does not come for free). It is a reconnaissance call -
optional, and not decisive evidence on its own.

**4. `query_metrics(service, start?, end?, metric?)`** - the service's metric
time series (`error_rate`, `latency_p95`, `throughput`) over the window, sorted by
`ts`, plus a `summary` with `peak_error_rate`, `peak_latency_p95` and
`window_start_error_rate` (= the first point of the requested window -
deliberately NOT a pre-incident baseline: a window that starts at the onset
returns the already-degraded value, and it is up to the agent to pick a window
that includes the healthy period). `metric` (enum) restricts the series to a
single metric (the summary is unaffected); the window is open-ended if
`start`/`end` are omitted. **This is where the agent infers when the error
started (the onset)**, which then bounds the windows of subsequent calls.
Returns `{error: ...}` for an invalid service or metric.

**5. `search_logs(service, start?, end?, query?)`** - the service's log entries in
the window, sorted by `ts`. `query` is a **case-insensitive** substring filter on
the message. Provides the qualitative evidence (e.g. the stack trace that points
at the culprit component).

**6. `get_deployments(service[], start?, end?)`** - deploy history (`deploy_id`,
`commit`, `author`, `summary`) in the window, sorted by `ts`. The parameter is
always a list (one service = one-element list); with several services the deploys
are merged in time order, each tagged with its service. If any name in the list is
unknown, the whole call returns `{error: ...}`. Correlating the symptom onset with
a recent deploy is rule R1 - without this call, attributing the cause to a deploy
is speculation. For the `ToolCallEvaluator`, a batched call covers each service it
names, so a requirement written for one service is met by a batch that includes it.

**7. `get_service_dependencies(service)`** - the service's **direct** `upstream`
and `downstream` neighbors (within the fixture). Reveals the **upstream** service
to investigate next (`cascade`: the root cause is further up the chain) and the
**downstream** services the impact can reach. Since only direct neighbors are
returned, the full blast radius (`impact`) requires walking the graph with
repeated calls - this is what forces chaining across services.

### Cross-cutting notes

- **Window** `[start, end]` is inclusive; omitting a side = no bound on that side.
- **Service names** are resolved case- and whitespace-insensitively (`Checkout`,
  ` checkout ` → `checkout`); returns always use the canonical name.
- **Errors are not exceptions:** an unknown service/metric/incident, an unknown
  tool, or bad arguments return a `{error: ...}` dict (still recorded in the
  trace); the agent has to handle it (no crash).
- **Strategy-neutral descriptions.** The schemas describe what each tool does but
  *not* how to investigate - strategy lives in the `system_prompt`, which is the
  experimental variable. Changing the prompt does not change the tools
  (controlled variable).
- **Chaining is not prescribed.** No tool returns "the cause". The typical path is
  `list_incidents`/`get_incident` → `query_metrics` (find the onset) →
  `search_logs` / `get_deployments` in that window → `get_service_dependencies`
  (move upstream) → repeat on the service above. Skipping a step leaves the
  conclusion unjustified - exactly what the `ToolCallEvaluator` captures.
