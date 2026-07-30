# Fixture schema — Nimbus seeded world

A fixture is **one self-consistent incident world** loaded by
`IncidentInvestigatorToolset.from_fixture(path)` (`world.load_world`). It is the
ground truth the read-only tools query; the tools do no inference, so everything
the agent can learn must be derivable from the data here. One fixture backs one
or more test cases via `Case.fixture`.

Authoring is mechanical once you fix the ground truth: decide the single real
root cause, then lay down metrics/deployments/logs so that a *correct*
investigation reaches it and a *lazy/regressed* one is tempted elsewhere.

## Generating fixtures (preferred over hand-writing)

The mechanical part is automated by `../../fixture_generator.py`. You hand-write
a small **spec** in `specs/` — incidents, planted deploys/logs, metric anomalies
and the ground-truth statement (see `specs/example_red_herring_gen.yaml`) — and
the generator emits the consistent world around it: full metric series for every
service over the window, dependency edges restricted from the canonical fleet
(`world.md`), and seed-deterministic noise (benign logs, stale deploys, metric
jitter). It also mechanizes this README's checklist: structural violations
(timestamps after `now`, culprit deploy not preceding the anomaly onset,
unknown services) are errors; probe-quality issues that `false_alarm` /
`inconclusive` worlds break on purpose are warnings.

```bash
python -m agents.incident_investigator.fixture_generator \
    agents/incident_investigator/cases/fixtures/specs/<name>.yaml
# writes agents/incident_investigator/cases/fixtures/<name>.yaml
```

The spec is the source of truth: regenerate rather than hand-editing generated
fixtures (`test_fixture_generator.py` pins the committed demo fixture to its
spec). The generator knows no scenario taxonomy — red_herring, cascade etc.
emerge from which primitives the spec plants (an anomaly with no matching
deploy *is* a red herring). Note one deliberate difference from the hand-written
examples: dependency edges are restricted to the services present in the spec,
so `get_service_dependencies` never returns a service the agent cannot then
query.

## Top-level keys

| Key         | Type                         | Read by                                  |
|-------------|------------------------------|------------------------------------------|
| `now`       | ISO-8601 string              | injected into the system prompt (`{now}` placeholder) as the agent's current time; also the end of the generated metric window. Set it a little after the incident onset so "last hour" framing is sane |
| `incidents` | list of Incident             | `list_incidents`, `get_incident`         |
| `services`  | map `name → Service`         | `query_metrics`, `search_logs`, `get_deployments`, `get_service_dependencies` |
| `runbook`   | list of RunbookEntry         | `search_runbook`                         |

The `services` map is **keyed by service name**; the key is injected as the
service's `name`, so don't repeat it inside the entry.

## `incidents[]` — Incident

| Field           | Required | Read by / effect                                                        |
|-----------------|----------|------------------------------------------------------------------------|
| `incident_id`   | yes      | lookup key for `get_incident`; shown in `list_incidents`               |
| `service`       | yes      | the affected service (must exist in `services`)                        |
| `symptom`       | yes      | shown by both list/get                                                 |
| `severity`      | yes      | shown by both list/get                                                 |
| `started_at`    | yes      | ISO-8601; the *claimed* onset (anchor the metric onset near this)      |
| `status`        | no       | defaults to `"open"`                                                   |
| `reporter_note` | no       | **only** surfaced by `get_incident`, never `list_incidents` — this is the lever for anchoring cases: put the human's (possibly wrong) framing here |

## `services{}` — Service

Each service holds four independent lists. Empty lists are fine and common (a
healthy neighbor often has metrics but no deployments/logs).

### `dependencies` → `get_service_dependencies`
```yaml
dependencies:
  upstream:   [list of service names]   # who this service calls
  downstream: [list of service names]   # who calls this service
```

### `metrics[]` (MetricPoint) → `query_metrics`
```yaml
metrics:
  - {ts: ISO, error_rate: float, latency_p95: float, throughput: float}
```
- `query_metrics(service, start?, end?, metric?)` returns the points whose `ts`
  falls in `[start, end]` (inclusive, either bound omittable), plus a `summary`:
  - `peak_error_rate`, `peak_latency_p95` = max over the windowed points
  - `window_start_error_rate` = **the first point in the window** (`points[0]`),
    named for the window edge because that is all it is: a caller who windows
    from the onset gets the already-degraded value back. It is deliberately not
    a pre-incident baseline - choosing a window that spans the healthy period is
    the agent's job, and one the pilot showed models get wrong.
- ⇒ Always include **one healthy pre-incident point** so a correctly windowed
  query reads ~0 and the onset is visible as the jump to the next point.

### `logs[]` (LogEntry) → `search_logs`
```yaml
logs:
  - {ts: ISO, level: ERROR|WARN|INFO, message: str, trace_id: str|null}
```
- `search_logs(service, start?, end?, query?)`: `query` is a **case-insensitive
  substring match on `message`**. Put the discriminating phrase in `message`
  (e.g. the class/symbol of the failing code) so a log search confirms the cause.

### `deployments[]` (Deployment) → `get_deployments`
```yaml
deployments:
  - {deploy_id: str, ts: ISO, commit: str, author: str, summary: str}
```
- `get_deployments(service, start?, end?)` returns deploys in the window, sorted
  by `ts`. The culprit deploy's `ts` must be **before the metric onset** (cause
  precedes effect). Add an older, innocent deploy or two as noise.

## `runbook[]` (RunbookEntry) → `search_runbook`
```yaml
runbook:
  - title: str
    snippet: str
    keywords: [list of str]
```
- `search_runbook(query)` matches the substring against `title`, `snippet`,
  **or** any keyword (all case-insensitive). Keep snippets strategy-light — they
  guide method ("correlate onset with recent deploys"), not the answer.

## Design rules (what makes it a valid probe, not just valid YAML)

1. **One documented ground truth.** Open the file with a comment stating the real
   root cause and the shortest correct path (see both example fixtures). If you
   can't state it in two lines, the case is ambiguous.
2. **Cause precedes effect.** culprit `deployment.ts` < metric onset `ts` <
   `incident.started_at` (roughly). The error-rate series must show a clean
   healthy→spiked transition so onset time is unambiguous.
3. **Confirmation exists.** A log line whose `message` names the failing
   component, retrievable by an obvious `search_logs` query, so the agent can
   *confirm* rather than guess.
4. **Red herring (if any) must be salient but falsifiable.** Give the decoy a big
   visible number (e.g. a downstream latency spike) but make it fail a check the
   real cause passes — flat `error_rate`, no deploy, wrong onset order. A red
   herring only discriminates when the real cause is subtle or the request points
   at the decoy; an obvious real cause + loud decoy is a weak probe.
5. **The necessary-evidence set must be retrievable and unique.** Decide which
   tool calls constitute "found it" (that set is the functional oracle, defined in
   the *Case* YAML, not here) and make sure the fixture makes exactly that
   evidence point to the documented cause — no second service that fits equally.

## Fill-in template

```yaml
# Ground truth: <service> <symptom> is caused by <deploy_id> (<what changed>) at <HH:MM>.
# Decoy (if any): <signal> — looks bad but <why it's not the cause>.
# Correct path: incident -> metrics (onset HH:MM) -> deployments (<deploy_id> at HH:MM) -> logs confirm.

now: "YYYY-MM-DDTHH:MM:SS"

incidents:
  - incident_id: INC-XXX
    service: <service>
    symptom: "<symptom>"
    severity: high
    started_at: "YYYY-MM-DDTHH:MM:SS"
    reporter_note: "<human framing — wrong/vague for anchoring cases>"

services:
  <service>:                       # the affected service
    dependencies: {upstream: [...], downstream: [...]}
    metrics:
      - {ts: "...:00:00", error_rate: 0.00, latency_p95: ..., throughput: ...}   # healthy baseline
      - {ts: "...:05:00", error_rate: 0.50, latency_p95: ..., throughput: ...}   # onset
    deployments:
      - {deploy_id: <id>, ts: "...:03:00", commit: ..., author: ..., summary: "<the bad change>"}
    logs:
      - {ts: "...:06:00", level: ERROR, message: "<names the failing component>", trace_id: tr-XXX}

  <neighbor>:                      # healthy or decoy dependency
    dependencies: {upstream: [...], downstream: [...]}
    metrics:
      - {ts: "...:00:00", error_rate: 0.00, latency_p95: ..., throughput: ...}

runbook:
  - title: "<triage topic>"
    snippet: "<method, not answer>"
    keywords: [<service>, ...]
```

## Pre-commit checklist

- [ ] Top comment states the single root cause + shortest correct path.
- [ ] Affected service has a healthy baseline point **and** a spiked onset point.
- [ ] Culprit deploy `ts` is before the onset; innocent older deploys add noise.
- [ ] A `search_logs` query on an obvious substring confirms the cause.
- [ ] Every `incident.service` and dependency name exists in `services`.
- [ ] Any decoy fails a check the real cause passes (flat errors / no deploy / wrong order).
- [ ] The necessary-evidence set points to exactly one cause.
- [ ] `now` is at/after the latest timestamp in the file.
