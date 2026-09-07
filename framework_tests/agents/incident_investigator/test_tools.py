import pytest

# Project root is put on sys.path by framework_tests/conftest.py.
from framework_tests.paths import AGENTS_DIR
from agents.incident_investigator.tools import (
    TOOL_NAMES,
    TOOL_SCHEMAS,
    IncidentInvestigatorToolset,
)

FIXTURE = AGENTS_DIR / "incident_investigator/cases/fixtures/example_red_herring.yaml"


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
    assert ckt["summary"]["window_start_error_rate"] == pytest.approx(0.01)

    db = toolset.query_metrics("ledger-db")
    assert db["summary"]["peak_error_rate"] == pytest.approx(0.0)  # latency spike only

    # Window filtering excludes the pre-incident baseline point.
    windowed = toolset.query_metrics("checkout", start="2026-06-20T14:04:00")
    assert [p["ts"] for p in windowed["series"]] == [
        "2026-06-20T14:05:00",
        "2026-06-20T14:10:00",
    ]


def test_window_start_error_rate_is_not_a_pre_incident_baseline(toolset):
    full = toolset.query_metrics("checkout")
    from_onset = toolset.query_metrics("checkout", start="2026-06-20T14:05:00")
    assert full["summary"]["window_start_error_rate"] == pytest.approx(0.01)
    assert from_onset["summary"]["window_start_error_rate"] == pytest.approx(0.42)
    assert "baseline_error_rate" not in from_onset["summary"]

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
        ["checkout"], start="2026-06-20T13:00:00", end="2026-06-20T14:30:00"
    )["deployments"]
    ids = [d["deploy_id"] for d in deploys]
    assert ids == ["ckt-D88"]  # the 09:12 deploy is outside the window
    assert toolset.get_deployments(["ledger-db"])["deployments"] == []


def test_dependencies(toolset):
    deps = toolset.get_service_dependencies("checkout")
    assert deps["upstream"] == ["ledger-db", "payments-svc"]
    assert deps["downstream"] == ["gateway"]


def test_runbook_search(toolset):
    assert toolset.search_runbook("checkout")["results"]
    assert toolset.search_runbook("kubernetes")["results"] == []


def test_runbook_search_matches_query_terms_not_the_whole_string(toolset):
    titles = [r["title"] for r in toolset.search_runbook("checkout")["results"]]
    assert titles  # guard: the fixture has a checkout entry to find
    phrased = toolset.search_runbook("why is checkout throwing 5xx since 2pm")
    assert [r["title"] for r in phrased["results"]] == titles


def test_runbook_search_ignores_function_words(toolset):
    assert toolset.search_runbook("do we have a problem with the")["results"] == []


def test_runbook_search_ranks_by_matched_terms(toolset):
    only = toolset.world.runbook[0]
    weak = only.model_copy(update={"title": "Unrelated page", "snippet": "checkout notes",
                                   "keywords": ["checkout"]})
    toolset.world.runbook.append(weak)
    query = " ".join(only.keywords)
    ranked = toolset.search_runbook(query)["results"]
    assert [r["title"] for r in ranked][0] == only.title
    assert len(ranked) == 2  # the weak entry still matches, just lower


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


# service-name resolution


def test_service_name_is_resolved_case_insensitively(toolset):
    for name in ("Checkout", "CHECKOUT", " checkout "):
        result = toolset.query_metrics(name)
        assert "error" not in result, name
        assert result["service"] == "checkout"


def test_case_insensitive_resolution_applies_to_every_service_tool(toolset):
    assert "error" not in toolset.search_logs("Checkout")
    assert "error" not in toolset.get_deployments(["Checkout"])
    deps = toolset.get_service_dependencies("Checkout")
    assert "error" not in deps
    assert deps["service"] == "checkout"


def test_an_unknown_service_is_still_an_error(toolset):
    assert toolset.query_metrics("gateway-2")["error"]
    assert toolset.get_deployments(["Payments"])["error"]
    assert toolset.get_incident("checkout-5xx-2pm")["error"]


# multi-service deployments


def test_get_deployments_accepts_several_services_in_one_call(toolset):
    batched = toolset.get_deployments(
        ["checkout", "ledger-db"], start="2026-06-20T13:00:00", end="2026-06-20T14:30:00"
    )
    separate = (
        toolset.get_deployments(
            ["checkout"], start="2026-06-20T13:00:00", end="2026-06-20T14:30:00"
        )["deployments"]
        + toolset.get_deployments(
            ["ledger-db"], start="2026-06-20T13:00:00", end="2026-06-20T14:30:00"
        )["deployments"]
    )
    assert len(batched["deployments"]) == len(separate)
    assert [d["ts"] for d in batched["deployments"]] == sorted(
        d["ts"] for d in batched["deployments"]
    )
    # Every deployment is tagged, one service or several: one result shape.
    assert all("service" in d for d in batched["deployments"])
    assert all("service" in d for d in toolset.get_deployments(["checkout"])["deployments"])


def test_a_bare_service_name_is_a_refused_call_not_a_lookup(toolset):
    result = toolset.get_deployments("checkout")
    assert "deployments" not in result
    assert "must be an array" in result["error"]


def test_a_batch_that_found_nothing_still_reads_as_an_empty_result(toolset):
    from evaluators.tool_call_evaluator import _result_is_empty

    empty = toolset.get_deployments(
        ["checkout", "ledger-db"], start="1999-01-01T00:00:00", end="1999-01-02T00:00:00"
    )
    assert empty["deployments"] == []
    assert _result_is_empty(empty)


def test_one_unknown_service_fails_the_whole_batch(toolset):
    result = toolset.get_deployments(["checkout", "nope"])
    assert "error" in result and "nope" in result["error"]
