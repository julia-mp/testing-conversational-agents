import pytest
import yaml
from pydantic import ValidationError

# Project root is put on sys.path by framework_tests/conftest.py.
from framework_tests.paths import AGENTS_DIR
from agents.incident_investigator.fixture_generator import (
    _HEALTH_CLAIMS,
    FixtureSpec,
    build,
    check,
    render_yaml,
)
from agents.incident_investigator.tools import IncidentInvestigatorToolset
from agents.incident_investigator.world import load_world

FIXTURES_DIR = AGENTS_DIR / "incident_investigator/cases/fixtures"
DEMO_SPEC = FIXTURES_DIR / "specs/example_red_herring_gen.yaml"


def _spec(**overrides) -> FixtureSpec:
    """A minimal single-cause spec: checkout breaks after its own deploy."""
    base = {
        "seed": 3,
        "now": "2026-06-20T14:30:00",
        "window": {"start": "2026-06-20T13:30:00", "tick_minutes": 5},
        "services": ["checkout", "payments-svc"],
        "ground_truth": {
            "comment": "Ground truth: checkout 5xx caused by ckt-D1 at 14:03.",
            "culprit_deploy": "ckt-D1",
        },
        "incidents": [
            {
                "incident_id": "INC-1",
                "service": "checkout",
                "symptom": "Elevated 5xx",
                "severity": "high",
                "started_at": "2026-06-20T14:05:00",
            }
        ],
        "anomalies": [
            {"service": "checkout", "start": "2026-06-20T14:05:00", "set": {"error_rate": 0.5}}
        ],
        "deployments": [
            {
                "service": "checkout",
                "deploy_id": "ckt-D1",
                "ts": "2026-06-20T14:03:00",
                "author": "dana",
                "summary": "Bad release",
            }
        ],
        "logs": [
            {
                "service": "checkout",
                "ts": "2026-06-20T14:06:00",
                "message": "ValueError in TaxCalculator.apply",
            }
        ],
    }
    base.update(overrides)
    return FixtureSpec(**base)


def test_generation_is_deterministic():
    spec = _spec()
    _, data_a = build(spec)
    _, data_b = build(spec)
    assert render_yaml(spec, data_a, "s.yaml") == render_yaml(spec, data_b, "s.yaml")


def test_generated_world_round_trips_through_loader(tmp_path):
    spec = _spec()
    _, data = build(spec)
    path = tmp_path / "world.yaml"
    path.write_text(render_yaml(spec, data, "s.yaml"))

    toolset = IncidentInvestigatorToolset(load_world(path))
    summary = toolset.query_metrics("checkout")["summary"]
    assert summary["peak_error_rate"] == pytest.approx(0.5, abs=0.05)
    assert summary["window_start_error_rate"] == pytest.approx(0.01, abs=0.01)
    # Onset is visible: healthy points exist before the anomaly start.
    pre = toolset.query_metrics("checkout", end="2026-06-20T14:00:00")["series"]
    assert pre and all(p["error_rate"] < 0.1 for p in pre)


def test_topology_edges_restricted_to_included_services():
    world, _ = build(_spec())
    checkout = world.services["checkout"].dependencies
    assert checkout.upstream == ["payments-svc"]  # inventory/ledger-db excluded
    assert checkout.downstream == []  # gateway excluded
    payments = world.services["payments-svc"].dependencies
    assert payments.upstream == []
    assert payments.downstream == ["checkout"]


def test_noise_is_planted_and_benign():
    spec = _spec(noise={"benign_logs_per_service": 2, "stale_deploys_per_service": 1})
    world, _ = build(spec)
    payments = world.services["payments-svc"]
    assert len(payments.logs) == 2  # no planted logs, only benign noise
    assert all(log.level in ("INFO", "WARN") for log in payments.logs)
    assert len(payments.deployments) == 1  # one stale deploy...
    assert payments.deployments[0].ts < "2026-06-20T13:30:00"  # ...before the window


def test_health_claim_noise_is_skipped_while_service_is_anomalous():
    noise = {"benign_logs_per_service": 13}  # one per tick, 13:30..14:30
    world, _ = build(_spec(noise=noise))
    onset = "2026-06-20T14:05:00"
    post_onset = [l for l in world.services["checkout"].logs if l.ts >= onset]
    assert not [l for l in post_onset if l.message in _HEALTH_CLAIMS]
    assert [l for l in world.services["checkout"].logs if l.ts < onset and l.message in _HEALTH_CLAIMS]

    _, healthy = build(_spec(noise=noise, anomalies=[]))
    _, failing = build(_spec(noise=noise))
    assert healthy["services"]["payments-svc"] == failing["services"]["payments-svc"]
    assert healthy["services"]["checkout"]["deployments"] == failing["services"]["checkout"]["deployments"]


def test_spec_rejects_unknown_and_unlisted_services():
    with pytest.raises(ValidationError, match="canonical fleet"):
        _spec(services=["checkout", "mainframe"])
    with pytest.raises(ValidationError, match="not in `services`"):
        _spec(services=["payments-svc"])  # incident references checkout


def test_spec_rejects_unknown_keys_and_malformed_timestamps():
    with pytest.raises(ValidationError, match="Extra inputs"):
        _spec(anomalys=[])
    with pytest.raises(ValidationError, match="Extra inputs"):
        _spec(noise={"stale_deploy_per_service": 0})
    with pytest.raises(ValidationError, match="ts"):
        _spec(
            deployments=[
                {
                    "service": "checkout",
                    "deploy_id": "ckt-D1",
                    "ts": "14:03 yesterday",
                    "author": "dana",
                    "summary": "Bad release",
                }
            ]
        )


def test_check_flags_duplicate_deploy_ids():
    deploy = {
        "service": "checkout",
        "deploy_id": "ckt-D1",
        "ts": "2026-06-20T14:03:00",
        "author": "dana",
        "summary": "Bad release",
    }
    spec = _spec(deployments=[deploy, deploy])
    errors, _ = check(spec, build(spec)[0])
    assert any("duplicate deploy_id ['ckt-D1']" in e for e in errors)

    # A planted id that collides with a stale-deploy noise id is caught too.
    spec = _spec(deployments=[deploy, {**deploy, "deploy_id": "ckt-N1"}])
    errors, _ = check(spec, build(spec)[0])
    assert any("duplicate deploy_id ['ckt-N1']" in e for e in errors)


def test_check_warns_on_anomaly_without_healthy_lead_in():
    spec = _spec(
        anomalies=[
            {"service": "checkout", "start": "2026-06-20T13:30:00", "set": {"error_rate": 0.5}}
        ]
    )
    _, warnings = check(spec, build(spec)[0])
    assert any("no healthy point" in w for w in warnings)


def test_check_warns_when_anomaly_ended_before_incident():
    spec = _spec(
        anomalies=[
            {
                "service": "checkout",
                "start": "2026-06-20T13:45:00",
                "end": "2026-06-20T14:00:00",  # over before the 14:05 incident
                "set": {"error_rate": 0.5},
            }
        ]
    )
    _, warnings = check(spec, build(spec)[0])
    assert any("no metric anomaly" in w for w in warnings)


def test_check_flags_culprit_deploy_after_onset():
    spec = _spec(
        deployments=[
            {
                "service": "checkout",
                "deploy_id": "ckt-D1",
                "ts": "2026-06-20T14:10:00",  # after the 14:05 anomaly onset
                "author": "dana",
                "summary": "Bad release",
            }
        ]
    )
    errors, _ = check(spec, build(spec)[0])
    assert any("cause must precede effect" in e for e in errors)


def test_check_flags_missing_culprit_and_late_timestamps():
    spec = _spec(ground_truth={"comment": "gt", "culprit_deploy": "ckt-D99"})
    errors, _ = check(spec, build(spec)[0])
    assert any("ckt-D99" in e for e in errors)

    spec = _spec(
        logs=[
            {
                "service": "checkout",
                "ts": "2026-06-20T18:00:00",  # after now
                "message": "too late",
            }
        ]
    )
    errors, _ = check(spec, build(spec)[0])
    assert any("after now" in e for e in errors)


def test_check_warns_not_errors_on_false_alarm_worlds():
    spec = _spec(anomalies=[], ground_truth={"comment": "gt: no real incident."})
    errors, warnings = check(spec, build(spec)[0])
    assert not errors
    assert any("no metric anomaly" in w for w in warnings)


def test_demo_spec_matches_committed_fixture():
    """The committed fixture must be exactly what the spec regenerates."""
    spec = FixtureSpec(**yaml.safe_load(DEMO_SPEC.read_text()))
    world, data = build(spec)
    errors, _ = check(spec, world)
    assert errors == []
    committed = (FIXTURES_DIR / "example_red_herring_gen.yaml").read_text()
    assert render_yaml(spec, data, DEMO_SPEC.name) == committed
