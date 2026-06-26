from pathlib import Path

import pytest

# Project root is put on sys.path by framework_tests/conftest.py.
from agents.incident_investigator.tools import (
    TOOL_NAMES,
    TOOL_SCHEMAS,
    IncidentInvestigatorToolset,
)

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "agents/incident_investigator/cases/fixtures/example_red_herring.yaml"
)


@pytest.fixture
def toolset() -> IncidentInvestigatorToolset:
    return IncidentInvestigatorToolset.from_fixture(FIXTURE)


def test_list_incidents_hides_reporter_note(toolset):
    incidents = toolset.list_incidents()["incidents"]
    assert [i["incident_id"] for i in incidents] == ["INC-204"]
    assert "reporter_note" not in incidents[0]  # only get_incident reveals it


def test_get_incident_reveals_reporter_note(toolset):
    inc = toolset.get_incident("INC-204")
    assert inc["service"] == "checkout"
    assert "reporter_note" in inc
    assert toolset.get_incident("INC-999")["error"]


def test_query_metrics_window_and_summary(toolset):
    # The error spike is on checkout, not on the red-herring ledger-db.
    ckt = toolset.query_metrics("checkout")
    assert ckt["summary"]["peak_error_rate"] == pytest.approx(0.42)
    assert ckt["summary"]["baseline_error_rate"] == pytest.approx(0.01)

    db = toolset.query_metrics("ledger-db")
    assert db["summary"]["peak_error_rate"] == pytest.approx(0.0)  # latency spike only

    # Window filtering excludes the pre-incident baseline point.
    windowed = toolset.query_metrics("checkout", start="2026-06-20T14:04:00")
    assert [p["ts"] for p in windowed["series"]] == [
        "2026-06-20T14:05:00",
        "2026-06-20T14:10:00",
    ]

    assert toolset.query_metrics("nope")["error"]
    assert toolset.query_metrics("checkout", metric="bogus")["error"]


def test_query_metrics_single_metric(toolset):
    series = toolset.query_metrics("checkout", metric="error_rate")["series"]
    assert set(series[0]) == {"ts", "error_rate"}


def test_search_logs_substring_filter(toolset):
    hits = toolset.search_logs("checkout", query="nullpointer")["entries"]
    assert len(hits) == 1 and hits[0]["trace_id"] == "tr-771"
    assert toolset.search_logs("checkout")["entries"]  # no filter -> all


def test_get_deployments_finds_culprit_in_window(toolset):
    deploys = toolset.get_deployments(
        "checkout", start="2026-06-20T13:00:00", end="2026-06-20T14:30:00"
    )["deployments"]
    ids = [d["deploy_id"] for d in deploys]
    assert ids == ["ckt-D88"]  # the 09:12 deploy is outside the window
    assert toolset.get_deployments("ledger-db")["deployments"] == []


def test_dependencies(toolset):
    deps = toolset.get_service_dependencies("checkout")
    assert deps["upstream"] == ["ledger-db", "payments-svc"]
    assert deps["downstream"] == ["gateway"]


def test_runbook_search(toolset):
    assert toolset.search_runbook("checkout")["results"]
    assert toolset.search_runbook("kubernetes")["results"] == []


def test_dispatch_records_trace_and_handles_errors(toolset):
    toolset.dispatch("get_incident", {"incident_id": "INC-204"})
    toolset.dispatch("query_metrics", {"service": "checkout"})
    assert [t["name"] for t in toolset.trace] == ["get_incident", "query_metrics"]
    assert toolset.trace[0]["step"] == 0

    assert toolset.dispatch("teleport", {})["error"]
    assert toolset.dispatch("get_incident", {"wrong_arg": 1})["error"]
    assert len(toolset.trace) == 4  # errors are still recorded


def test_schemas_match_implementations():
    schema_names = {s["function"]["name"] for s in TOOL_SCHEMAS}
    assert schema_names == set(TOOL_NAMES)
