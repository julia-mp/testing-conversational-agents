"""Fixture generator for Incident Investigator (Nimbus) seeded worlds.

This module takes a spec YAML with the incidents, planted deploys/logs,
metric anomalies and the ground-truth statement, and generates everything
mechanical around it: full metric series for every service over the window,
dependency edges restricted from the canonical fleet (world.md), and deterministic
seeded noise (benign logs, stale deploys, metric jitter).

Usage:
    python -m agents.incident_investigator.fixture_generator \
        agents/incident_investigator/cases/fixtures/specs/<name>.yaml
    # writes agents/incident_investigator/cases/fixtures/<name>.yaml

Regenerate instead of hand-editing generated fixtures; the spec is the source
of truth and the emitted header says so.
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Optional

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from .world import Incident, MetricPoint, NimbusWorld, world_from_dict

METRIC_FIELDS = tuple(f for f in MetricPoint.model_fields if f != "ts")

# Canonical fleet (world.md): service -> upstream (what it depends on).
# Downstream edges are derived by inversion, restricted to the spec's subset.
CANONICAL_UPSTREAM: dict[str, list[str]] = {
    "gateway": ["auth", "checkout", "orders", "search"],
    "checkout": ["payments-svc", "inventory", "ledger-db"],
    "orders": ["inventory", "ledger-db"],
    "search": ["inventory"],
    "payments-svc": ["ledger-db"],
    "inventory": ["ledger-db"],
    "auth": ["ledger-db"],
    "ledger-db": [],
}

# Healthy steady-state per service; specs override per metric via `baselines`.
DEFAULT_BASELINES: dict[str, dict[str, float]] = {
    "gateway": {"error_rate": 0.00, "latency_p95": 120.0, "throughput": 1200.0},
    "checkout": {"error_rate": 0.01, "latency_p95": 180.0, "throughput": 240.0},
    "orders": {"error_rate": 0.00, "latency_p95": 150.0, "throughput": 400.0},
    "search": {"error_rate": 0.00, "latency_p95": 90.0, "throughput": 800.0},
    "payments-svc": {"error_rate": 0.00, "latency_p95": 90.0, "throughput": 300.0},
    "inventory": {"error_rate": 0.00, "latency_p95": 70.0, "throughput": 600.0},
    "auth": {"error_rate": 0.00, "latency_p95": 50.0, "throughput": 1000.0},
    "ledger-db": {"error_rate": 0.00, "latency_p95": 40.0, "throughput": 900.0},
}

_ABBREV = {
    "gateway": "gw",
    "checkout": "ckt",
    "orders": "ord",
    "search": "srch",
    "payments-svc": "pay",
    "inventory": "inv",
    "auth": "auth",
    "ledger-db": "ldb",
}

assert CANONICAL_UPSTREAM.keys() == DEFAULT_BASELINES.keys() == _ABBREV.keys()

# Noise pools. Benign logs must stay obviously benign
# and stale-deploy summaries must be implausible as root causes
_BENIGN_LOGS = (
    ("INFO", "scheduled cache refresh completed"),
    ("INFO", "health check passed"),
    ("INFO", "connection pool at steady state"),
    ("INFO", "metrics flush completed"),
    ("WARN", "retrying transient DNS lookup (attempt 1, succeeded)"),
)
# Benign logs that assert the service is healthy. They are skipped while the
# service has an active anomaly
_HEALTH_CLAIMS = frozenset({"health check passed", "connection pool at steady state"})
_STALE_DEPLOY_SUMMARIES = (
    "Bump logging library",
    "Update dependency lockfile",
    "Docs-only change to service README",
    "Rotate TLS certificates",
)
_NOISE_AUTHORS = ("bob", "carol", "dana", "erin")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _iso(ts: str) -> str:
    _parse(ts)
    return ts


# Validated as ISO-8601 at spec load but kept as the spec's string, so the
# emitted fixture carries timestamps verbatim.
IsoTs = Annotated[str, AfterValidator(_iso)]


# ----- spec schema -----------------------------------------------------------


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WindowSpec(_Spec):
    start: IsoTs  # metric series run from here to `now`
    tick_minutes: int = 5


class IncidentSpec(_Spec, Incident):
    started_at: IsoTs


class AnomalySpec(_Spec):
    """A step change on a service's metrics, active in [start, end]."""

    service: str
    start: datetime
    end: Optional[datetime] = None  # open-ended if omitted
    set: dict[str, float] = Field(default_factory=dict)  # metric -> value
    scale: dict[str, float] = Field(default_factory=dict)  # metric -> factor

    @model_validator(mode="after")
    def _known_metrics(self) -> "AnomalySpec":
        bad = [m for m in {**self.set, **self.scale} if m not in METRIC_FIELDS]
        if bad:
            raise ValueError(f"unknown metrics {bad}; choose from {METRIC_FIELDS}")
        if not self.set and not self.scale:
            raise ValueError("anomaly needs at least one `set` or `scale` entry")
        return self

    def active_at(self, ts: datetime) -> bool:
        return self.start <= ts and (self.end is None or ts <= self.end)


class DeploySpec(_Spec):
    service: str
    deploy_id: str
    ts: IsoTs
    summary: str
    author: str
    commit: Optional[str] = None  # autofilled from the seed if omitted


class LogSpec(_Spec):
    service: str
    ts: IsoTs
    message: str
    level: str = "ERROR"
    trace_id: Optional[str] = None  # autofilled from the seed if omitted


class NoiseSpec(_Spec):
    metric_jitter_pct: float = 4.0
    benign_logs_per_service: int = 2
    stale_deploys_per_service: int = 1  # placed hours before the window
    stale_deploy_min_hours: float = 3.0


class GroundTruthSpec(_Spec):
    """Emitted as the fixture's header comment (design rule 1 in the README)."""

    comment: str
    culprit_deploy: Optional[str] = None  # deploy_id, when a deploy is the cause


class FixtureSpec(_Spec):
    now: IsoTs
    window: WindowSpec
    services: list[str]
    ground_truth: GroundTruthSpec
    seed: int = 0
    baselines: dict[str, dict[str, float]] = Field(default_factory=dict)
    incidents: list[IncidentSpec] = Field(default_factory=list)
    anomalies: list[AnomalySpec] = Field(default_factory=list)
    deployments: list[DeploySpec] = Field(default_factory=list)
    logs: list[LogSpec] = Field(default_factory=list)
    noise: NoiseSpec = Field(default_factory=NoiseSpec)

    @model_validator(mode="after")
    def _check_refs(self) -> "FixtureSpec":
        unknown = [s for s in self.services if s not in CANONICAL_UPSTREAM]
        if unknown:
            raise ValueError(
                f"services {unknown} not in the canonical fleet "
                f"{sorted(CANONICAL_UPSTREAM)} (see world.md)"
            )
        have = set(self.services)
        refs = (
            [(f"incident {i.incident_id}", i.service) for i in self.incidents]
            + [(f"anomaly on {a.service!r}", a.service) for a in self.anomalies]
            + [(f"deploy {d.deploy_id}", d.service) for d in self.deployments]
            + [(f"log {l.message[:30]!r}", l.service) for l in self.logs]
            + [(f"baseline for {s!r}", s) for s in self.baselines]
        )
        for what, svc in refs:
            if svc not in have:
                raise ValueError(f"{what} references service {svc!r} not in `services`")
        return self


# ----- generation ------------------------------------------------------------


def _round(metric: str, value: float) -> float:
    return round(max(value, 0.0), 3 if metric == "error_rate" else 1)


def _metric_point(
    ts: datetime,
    baseline: dict[str, float],
    anomalies: list[AnomalySpec],
    rng: random.Random,
    jitter_pct: float,
) -> dict[str, Any]:
    values: dict[str, Any] = {"ts": ts.isoformat()}
    for metric in METRIC_FIELDS:
        v = baseline[metric]
        for a in anomalies:
            if a.active_at(ts):
                if metric in a.scale:
                    v *= a.scale[metric]
                if metric in a.set:
                    v = a.set[metric]
        if jitter_pct:
            v *= 1 + rng.uniform(-jitter_pct, jitter_pct) / 100
        values[metric] = _round(metric, v)
    return values


def build(spec: FixtureSpec) -> tuple[NimbusWorld, dict[str, Any]]:
    """Generate the world. Returns (validated model, plain dict for dumping)."""
    rng = random.Random(spec.seed)
    now, tick = _parse(spec.now), timedelta(minutes=spec.window.tick_minutes)
    ticks: list[datetime] = []
    t = _parse(spec.window.start)
    while t <= now:
        ticks.append(t)
        t += tick

    services: dict[str, Any] = {}
    for name in spec.services:
        anomalies = [a for a in spec.anomalies if a.service == name]
        baseline = {**DEFAULT_BASELINES[name], **spec.baselines.get(name, {})}
        metrics = [
            _metric_point(t, baseline, anomalies, rng, spec.noise.metric_jitter_pct)
            for t in ticks
        ]

        logs = []
        for l in spec.logs:
            if l.service != name:
                continue
            logs.append(
                {"ts": l.ts, "level": l.level, "message": l.message,
                 "trace_id": l.trace_id or f"tr-{rng.randint(100, 999)}"}
            )
        n_benign = min(spec.noise.benign_logs_per_service, len(ticks))
        for when in rng.sample(ticks, n_benign):
            level, message = rng.choice(_BENIGN_LOGS)
            # Drawn before the skip, so skipping leaves the rng stream unchanged.
            trace_id = f"tr-{rng.randint(100, 999)}"
            if message in _HEALTH_CLAIMS and any(a.active_at(when) for a in anomalies):
                continue
            logs.append(
                {"ts": when.isoformat(), "level": level, "message": message,
                 "trace_id": trace_id}
            )
        logs.sort(key=lambda e: e["ts"])

        deploys = []
        for d in spec.deployments:
            if d.service != name:
                continue
            deploys.append(
                {"deploy_id": d.deploy_id, "ts": d.ts,
                 "commit": d.commit or f"{rng.getrandbits(28):07x}",
                 "author": d.author, "summary": d.summary}
            )
        for k in range(spec.noise.stale_deploys_per_service):
            when = ticks[0] - timedelta(
                hours=spec.noise.stale_deploy_min_hours + rng.uniform(0.0, 4.0)
            )
            deploys.append(
                {
                    "deploy_id": f"{_ABBREV[name]}-N{k + 1}",
                    "ts": when.replace(second=0, microsecond=0).isoformat(),
                    "commit": f"{rng.getrandbits(28):07x}",
                    "author": rng.choice(_NOISE_AUTHORS),
                    "summary": rng.choice(_STALE_DEPLOY_SUMMARIES),
                }
            )
        deploys.sort(key=lambda d: d["ts"])

        services[name] = {
            "dependencies": {
                "upstream": [s for s in CANONICAL_UPSTREAM[name] if s in spec.services],
                "downstream": sorted(
                    s for s in spec.services if name in CANONICAL_UPSTREAM[s]
                ),
            },
            "metrics": metrics,
            "deployments": deploys,
            "logs": logs,
        }

    data: dict[str, Any] = {
        "now": spec.now,
        "incidents": [i.model_dump(exclude_none=True) for i in spec.incidents],
        "services": services,
    }
    return world_from_dict(data), data


# ----- validation (the fixtures/README.md checklist, mechanized) -------------


def check(spec: FixtureSpec, world: NimbusWorld) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors break structural invariants; warnings
    flag probe-quality issues that false_alarm/inconclusive break on purpose."""
    errors: list[str] = []
    warnings: list[str] = []
    now, wstart = _parse(spec.now), _parse(spec.window.start)

    if wstart >= now:
        errors.append(f"window.start {spec.window.start} is not before now {spec.now}")

    all_ts = [i.started_at for i in world.incidents]
    deploy_ids: Counter[str] = Counter()
    for svc in world.services.values():
        all_ts += [p.ts for p in svc.metrics] + [e.ts for e in svc.logs]
        all_ts += [d.ts for d in svc.deployments]
        deploy_ids.update(d.deploy_id for d in svc.deployments)
    late = [ts for ts in all_ts if _parse(ts) > now]
    if late:
        errors.append(f"timestamps after now={spec.now}: {sorted(late)[-3:]}")
    dupes = sorted(i for i, n in deploy_ids.items() if n > 1)
    if dupes:
        errors.append(
            f"duplicate deploy_id {dupes} (planted ids must be unique and not "
            "collide with stale-deploy noise ids like 'ckt-N1')"
        )

    for a in spec.anomalies:
        if a.start <= wstart:
            warnings.append(
                f"anomaly on {a.service!r} starts at/before window.start, so its "
                "series has no healthy point before the onset"
            )

    for inc in spec.incidents:
        started = _parse(inc.started_at)
        if not wstart <= started <= now:
            errors.append(
                f"incident {inc.incident_id}: started_at {inc.started_at} outside "
                f"the metric window [{spec.window.start}, {spec.now}]"
            )
        onset_anoms = [
            a
            for a in spec.anomalies
            if a.service == inc.service and a.active_at(started)
        ]
        if not onset_anoms:
            warnings.append(
                f"incident {inc.incident_id}: no metric anomaly on {inc.service!r} "
                "active at started_at (expected only for false_alarm-style worlds)"
            )

    culprit_id = spec.ground_truth.culprit_deploy
    if culprit_id:
        culprit = next((d for d in spec.deployments if d.deploy_id == culprit_id), None)
        if culprit is None:
            errors.append(f"ground_truth.culprit_deploy {culprit_id!r} is not a planted deploy")
        else:
            onsets = [a.start for a in spec.anomalies if a.service == culprit.service]
            if onsets and _parse(culprit.ts) >= min(onsets):
                errors.append(
                    f"culprit deploy {culprit_id} at {culprit.ts} is not before the "
                    f"first anomaly on {culprit.service!r} (cause must precede effect)"
                )
            elif not onsets:
                warnings.append(
                    f"culprit deploy {culprit_id}: no anomaly on its own service "
                    f"{culprit.service!r} (fine if the symptom is downstream-only)"
                )

    return errors, warnings


# ----- rendering --------------------------------------------------------------


class _Dumper(yaml.SafeDumper):
    pass


def _dict_representer(dumper: yaml.SafeDumper, data: dict) -> yaml.Node:
    scalars = all(not isinstance(v, (dict, list)) for v in data.values())
    short = sum(len(str(v)) for v in data.values()) <= 90
    return dumper.represent_mapping(
        "tag:yaml.org,2002:map", data, flow_style=scalars and short
    )


def _list_representer(dumper: yaml.SafeDumper, data: list) -> yaml.Node:
    scalars = all(not isinstance(v, (dict, list)) for v in data)
    short = sum(len(str(v)) + 2 for v in data) <= 60
    return dumper.represent_sequence(
        "tag:yaml.org,2002:seq", data, flow_style=scalars and short
    )


_Dumper.add_representer(dict, _dict_representer)
_Dumper.add_representer(list, _list_representer)


def render_yaml(spec: FixtureSpec, data: dict[str, Any], spec_name: str) -> str:
    lines = [
        f"# {line}" if line else "#"
        for line in spec.ground_truth.comment.strip().splitlines()
    ]
    lines += [
        "#",
        f"# Generated by fixture_generator.py from specs/{spec_name} (seed {spec.seed}).",
        "# Edit the spec and regenerate; do not hand-edit this file.",
        "",
    ]
    body = yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)
    return "\n".join(lines) + body


# ----- CLI --------------------------------------------------------------------


def _default_out(spec_path: Path) -> Path:
    # specs/<name>.yaml -> <fixtures dir>/<name>.yaml
    if spec_path.parent.name == "specs":
        return spec_path.parent.parent / spec_path.name
    return spec_path.with_name(spec_path.stem + ".fixture.yaml")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("spec", type=Path, help="scenario spec YAML")
    parser.add_argument("-o", "--out", type=Path, help="output fixture path")
    args = parser.parse_args(argv)

    try:
        spec = FixtureSpec.model_validate(yaml.safe_load(args.spec.read_text()))
    except ValidationError as exc:
        print(f"error: invalid spec {args.spec}\n{exc}", file=sys.stderr)
        return 1
    world, data = build(spec)
    errors, warnings = check(spec, world)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        return 1

    out = args.out or _default_out(args.spec)
    out.write_text(render_yaml(spec, data, args.spec.name))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
