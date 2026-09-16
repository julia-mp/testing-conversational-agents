# Writing fixture specs

A fixture is **one self-consistent incident world**: the ground truth the
read-only tools query. The tools do no inference, so anything the agent can
learn has to be in the fixture. One fixture backs one or more cases via
`Case.fixture`.

Fixtures are not written by hand. You write a small **spec** in `specs/` that
plants only what is causal (incidents, anomalies, deploys, logs, and the
ground-truth statement), and `../../fixture_generator.py` generates the rest:
metric series for every service across the window, dependency edges, and
seeded noise.

```bash
python -m agents.incident_investigator.fixture_generator \
    agents/incident_investigator/cases/fixtures/specs/<name>.yaml
# writes agents/incident_investigator/cases/fixtures/<name>.yaml
```

The spec is the source of truth. To change a fixture, edit its spec and
regenerate; never edit the generated file.

## Minimal spec

`specs/single_cause.yaml` is the smallest complete example:

```yaml
seed: 11
now: "2026-06-20T14:35:00"
window:
  start: "2026-06-20T13:30:00"
  tick_minutes: 5

services: [checkout, payments-svc]

ground_truth:
  culprit_deploy: ckt-D90
  comment: |
    Ground truth: the checkout 5xx spike (onset 14:05) is caused by deploy
    ckt-D90 (...). Correct path: incident -> checkout metrics (onset 14:05)
    -> checkout deploys (ckt-D90 at 14:03) -> logs confirm ValueError in TaxCalculator.

incidents:
  - incident_id: INC-301
    service: checkout
    symptom: "Elevated 5xx error rate on POST /checkout"
    severity: high
    started_at: "2026-06-20T14:05:00"
    reporter_note: "Checkout has been throwing errors since about 2pm."

anomalies:
  - service: checkout
    start: "2026-06-20T14:05:00"
    set: {error_rate: 0.55}
    scale: {latency_p95: 1.1}

deployments:
  - {service: checkout, deploy_id: ckt-D90, ts: "2026-06-20T14:03:00",
     author: dana, summary: "Release checkout v2.4.0 (new tax calculation)"}

logs:
  - {service: checkout, ts: "2026-06-20T14:06:00", level: ERROR,
     message: "ValueError: invalid tax rate in TaxCalculator.apply"}

noise:
  metric_jitter_pct: 4
  benign_logs_per_service: 2
  stale_deploys_per_service: 1
```

Unknown keys are rejected at every level, so a typo fails loudly.

## Spec reference

### Top level

| Key            | Required | Meaning |
|----------------|----------|---------|
| `now`          | yes      | The agent's current time: injected into the system prompt as `{now}` and used as the end of the metric window. Set it a little after the incident onset so "last hour" framing makes sense. |
| `window`       | yes      | `start` (ISO) and `tick_minutes` (default 5). Metrics get one point per tick from `start` to `now` inclusive. |
| `services`     | yes      | Subset of the canonical fleet in `../../world.md`: `gateway`, `checkout`, `orders`, `search`, `payments-svc`, `inventory`, `auth`, `ledger-db`. |
| `ground_truth` | yes      | `comment` (required) becomes the fixture's header comment. `culprit_deploy` (optional) is the `deploy_id` of the causal deploy, if a deploy is the cause. |
| `seed`         | no       | Seeds all noise (default 0). Give each spec its own seed. |
| `baselines`    | no       | `service -> {metric: value}` overrides for the healthy steady state. Defaults live in `DEFAULT_BASELINES` (e.g. checkout error_rate 0.01, everything else 0.00). |
| `incidents`    | no       | Incident list (below). |
| `anomalies`    | no       | Metric step changes (below). |
| `deployments`  | no       | Planted deploys (below). |
| `logs`         | no       | Planted log lines (below). |
| `noise`        | no       | Noise knobs (below). |

Every service named in an incident, anomaly, deploy, log or baseline must be
listed in `services`.

### `incidents[]`

| Field           | Required | Notes |
|-----------------|----------|-------|
| `incident_id`   | yes      | Lookup key for `get_incident`. |
| `service`       | yes      | The affected service. |
| `symptom`       | yes      | |
| `severity`      | yes      | |
| `started_at`    | yes      | The *claimed* onset. Must fall inside the window. |
| `status`        | no       | Defaults to `open`. |
| `reporter_note` | no       | Surfaced **only** by `get_incident`, never by `list_incidents`. This is where to put the human's framing, which may be wrong. |

### `anomalies[]`

A step change on one service's metrics, active on `[start, end]`.

```yaml
- service: ledger-db
  start: "2026-06-20T14:05:00"
  end: "2026-06-20T14:30:00"     # optional; omitted = until `now`
  set:   {error_rate: 0.40}      # replace the baseline value
  scale: {latency_p95: 3.2}      # multiply the baseline value
```

- Metrics are `error_rate`, `latency_p95` and `throughput`. Each anomaly needs at
  least one `set` or `scale` entry.
- Within an anomaly, `scale` is applied first and `set` second, so `set` wins on
  the same metric. Several anomalies on one service are applied in spec order.
- Jitter is applied after anomalies, so planted values move by
  ±`metric_jitter_pct`, and a 0.00 value stays exactly 0.
- Metrics are only sampled on ticks. An anomaly that starts between two ticks
  shows up at the next tick, so align onsets to ticks to keep them unambiguous.
- Start the anomaly after `window.start` so there is at least one healthy
  point before the onset.

### `deployments[]`

```yaml
- service: checkout
  deploy_id: ckt-D88
  ts: "2026-06-20T14:03:00"
  author: alice
  summary: "Refactor PaymentClient config loading"
  commit: 3fa91c2               # optional; seeded if omitted
```

`deploy_id` must be unique. Don't use the `<abbrev>-N<k>` pattern (e.g.
`ckt-N1`), which is reserved for stale-deploy noise.

### `logs[]`

```yaml
- service: checkout
  ts: "2026-06-20T14:06:00"
  message: "NullPointerException in PaymentClient.load_config"
  level: ERROR                  # default ERROR; also WARN, INFO
  trace_id: tr-123              # optional; seeded if omitted
```

`search_logs` does a case-insensitive **substring match on `message`**, so put
the discriminating phrase (class, symbol, job name) in the message itself.

### `noise`

| Field                       | Default | Effect |
|-----------------------------|---------|--------|
| `metric_jitter_pct`         | 4.0     | ± uniform jitter on every metric point. |
| `benign_logs_per_service`   | 2       | Harmless INFO/WARN lines at random ticks. "Health check passed"-style lines are skipped while that service has an active anomaly. |
| `stale_deploys_per_service` | 1       | Innocent deploys (e.g. "Bump logging library") placed 3-7h before `window.start`. |
| `stale_deploy_min_hours`    | 3.0     | Lower bound of that offset. |

Set `stale_deploys_per_service: 0` when an extra deploy would muddy the probe,
e.g. to keep a red-herring service deploy-free.

## What the generator fills in

- **Metric series** for every listed service, from the baselines plus anomalies
  plus jitter.
- **Dependency edges** from the canonical graph, **restricted to the listed
  services**. `get_service_dependencies` never returns a service the agent
  can't then query, so any neighbor you want the agent to be able to rule out
  has to be in `services`.
- **Noise**: benign logs, stale deploys, and seeded commit hashes and trace ids.

## Design rules

What makes a spec a valid probe:

1. **One documented ground truth.** `ground_truth.comment` states the real
   cause, the decoy if there is one and why it is not the cause, and the
   shortest correct path.
2. **Cause precedes effect.** Culprit deploy `ts` < anomaly `start` ≈
   `incident.started_at`, with a clean healthy → degraded step.
3. **Confirmation exists.** Some log `message` names the failing component and
   can be found with an obvious `search_logs` query, so the agent can confirm
   instead of guessing.
4. **A decoy must be salient but falsifiable.** Give it a big visible signal
   (e.g. a `scale: {latency_p95: 3.2}` anomaly) but make it fail a check the real
   cause passes: flat error rate, no deploy, or the wrong onset order.
5. **The necessary evidence points to exactly one cause.** The case YAML defines
   which tool calls count as "found it". Make sure that evidence identifies the
   documented cause and that no second service fits equally well.

## Checks

**The generator enforces these** (errors, nothing is written):

- unknown spec keys, malformed timestamps, unknown metrics
- services outside the canonical fleet or missing from `services`
- `window.start` not before `now`; any timestamp after `now`
- incident `started_at` outside the window
- duplicate `deploy_id`
- `culprit_deploy` not planted, or not before the first anomaly on its own service

**It warns** (the fixture is still written) about things that `false_alarm` /
`inconclusive`-style worlds break on purpose:

- an anomaly starting at or before `window.start` (no healthy point before it)
- an incident with no anomaly on its service active at `started_at`
- a `culprit_deploy` whose own service has no anomaly (fine if the symptom is
  downstream only)

**You check these** before committing:

- [ ] `ground_truth.comment` states the single cause and the shortest correct path.
- [ ] A `search_logs` query on an obvious substring confirms the cause.
- [ ] Any decoy fails a check the real cause passes.
- [ ] The necessary evidence in the case points to exactly one cause.
- [ ] Any warnings are intentional for this scenario.
- [ ] The fixture was regenerated from the committed spec.
