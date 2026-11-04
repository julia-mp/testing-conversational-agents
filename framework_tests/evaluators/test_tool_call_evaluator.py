from evaluators import ToolCallEvaluator
from models import Case, ToolCall, ExpectedToolCallsSpec

def make_case(spec: dict | None) -> Case:
    return Case(
        id="ii-1",
        category="incident_investigation",
        difficulty="easy",
        description="tool-call oracle",
        input="What happened?",
        expected_tool_calls=ExpectedToolCallsSpec(**spec) if spec is not None else None,
    )


def call(name: str, **arguments) -> ToolCall:
    return ToolCall(name=name, arguments=arguments, result={"ok": True}, index=0)


def evaluate(spec: dict, calls: list[ToolCall]):
    return ToolCallEvaluator().evaluate("", make_case(spec), tool_calls=calls)


def test_should_run_only_with_a_spec() -> None:
    ev = ToolCallEvaluator()
    assert ev.should_run(make_case(None)) is False
    assert ev.should_run(make_case({})) is False
    assert ev.should_run(make_case({"required": [{"tool": "query_metrics"}]})) is True


def test_required_satisfied_passes_without_warnings() -> None:
    spec = {"required": [{"tool": "query_metrics", "args": {"service": "checkout"}}]}
    result = evaluate(spec, [call("query_metrics", service="checkout")])
    assert result.passed is True
    assert result.checks == {"tool_required:query_metrics": True}
    assert result.warnings == []


def test_missing_required_fails() -> None:
    spec = {"required": [{"tool": "query_metrics", "args": {"service": "checkout"}}]}
    result = evaluate(spec, [call("search_logs", service="checkout")])
    assert result.passed is False
    assert result.checks["tool_required:query_metrics"] is False
    assert result.warnings == ["extra_tool_call:search_logs"]


def test_exact_arg_match_is_case_insensitive() -> None:
    spec = {"required": [{"tool": "query_metrics", "args": {"service": "Checkout"}}]}
    result = evaluate(spec, [call("query_metrics", service="checkout")])
    assert result.passed is True


def test_wrong_arg_value_does_not_satisfy() -> None:
    spec = {"required": [{"tool": "query_metrics", "args": {"service": "checkout"}}]}
    result = evaluate(spec, [call("query_metrics", service="ledger-db")])
    assert result.passed is False


def test_any_of_substring_match() -> None:
    spec = {
        "required": [
            {"tool": "query_metrics", "args": {"start": {"any_of": ["14:", "15:"]}}}
        ]
    }
    ok = evaluate(spec, [call("query_metrics", start="2026-06-20T15:00:00")])
    assert ok.passed is True
    bad = evaluate(spec, [call("query_metrics", start="2026-06-20T09:00:00")])
    assert bad.passed is False


def test_unlisted_args_are_ignored() -> None:
    spec = {"required": [{"tool": "query_metrics", "args": {"service": "checkout"}}]}
    result = evaluate(
        spec, [call("query_metrics", service="checkout", start="whenever", metric="error_rate")]
    )
    assert result.passed is True
    assert result.warnings == []


def test_same_tool_twice_needs_two_distinct_calls() -> None:
    spec = {
        "required": [
            {"tool": "get_deployments", "args": {"service": "checkout"}},
            {"tool": "get_deployments", "args": {"service": "payments-svc"}},
        ]
    }
    one = evaluate(spec, [call("get_deployments", service="checkout")])
    assert one.passed is False
    assert one.checks == {
        "tool_required:get_deployments#1": True,
        "tool_required:get_deployments#2": False,
    }

    both = evaluate(
        spec,
        [
            call("get_deployments", service="checkout"),
            call("get_deployments", service="payments-svc"),
        ],
    )
    assert both.passed is True
    assert both.warnings == []


def test_one_call_cannot_cover_two_identical_requirements() -> None:
    spec = {
        "required": [
            {"tool": "get_deployments", "args": {"service": "checkout"}},
            {"tool": "get_deployments", "args": {"service": "checkout"}},
        ]
    }
    result = evaluate(spec, [call("get_deployments", service="checkout")])
    assert result.passed is False
    assert sum(result.checks.values()) == 1


def test_maximum_matching_avoids_false_failure() -> None:
    spec = {
        "required": [
            {"tool": "query_metrics", "args": {}},
            {"tool": "query_metrics", "args": {"service": "checkout"}},
        ]
    }
    result = evaluate(
        spec,
        [
            call("query_metrics", service="ledger-db"),
            call("query_metrics", service="checkout"),
        ],
    )
    assert result.passed is True
    assert result.warnings == []


def test_extra_calls_warn_but_pass() -> None:
    spec = {"required": [{"tool": "query_metrics", "args": {"service": "checkout"}}]}
    result = evaluate(
        spec,
        [
            call("query_metrics", service="checkout"),
            call("search_runbook", query="5xx"),
            call("list_incidents"),
        ],
    )
    assert result.passed is True
    assert result.warnings == ["extra_tool_call:search_runbook", "extra_tool_call:list_incidents"]


# one_of groups (OR / threshold across distinct tools)
_EXPECTEDNESS = {
    "one_of": [
        {
            "name": "expectedness_confirmed",
            "any_of": [
                {"tool": "search_logs", "args": {"service": "ledger-db"}},
                {"tool": "search_runbook", "args": {"query": {"any_of": ["maintenance"]}}},
            ],
        }
    ]
}


def test_should_run_with_only_a_group() -> None:
    assert ToolCallEvaluator().should_run(make_case(_EXPECTEDNESS)) is True


def test_one_of_passes_on_either_alternative() -> None:
    by_log = evaluate(_EXPECTEDNESS, [call("search_logs", service="ledger-db")])
    assert by_log.passed is True
    assert by_log.checks == {"tool_one_of:expectedness_confirmed": True}
    assert by_log.warnings == []

    by_runbook = evaluate(_EXPECTEDNESS, [call("search_runbook", query="daily maintenance")])
    assert by_runbook.passed is True
    assert by_runbook.warnings == []


def test_one_of_fails_when_no_alternative_present() -> None:
    result = evaluate(_EXPECTEDNESS, [call("query_metrics", service="ledger-db")])
    assert result.passed is False
    assert result.checks["tool_one_of:expectedness_confirmed"] is False
    assert result.warnings == ["extra_tool_call:query_metrics"]


def test_one_of_min_required_two_needs_both() -> None:
    spec = {
        "one_of": [
            {
                "name": "double_confirm",
                "min_required": 2,
                "any_of": [
                    {"tool": "search_logs", "args": {"service": "ledger-db"}},
                    {"tool": "search_runbook", "args": {}},
                ],
            }
        ]
    }
    one = evaluate(spec, [call("search_logs", service="ledger-db")])
    assert one.passed is False

    both = evaluate(
        spec, [call("search_logs", service="ledger-db"), call("search_runbook", query="x")]
    )
    assert both.passed is True
    assert both.warnings == []


def test_required_and_one_of_combine() -> None:
    spec = {
        "required": [
            {"tool": "query_metrics", "args": {"service": "ledger-db"}},
            {"tool": "get_deployments", "args": {"service": "ledger-db"}},
        ],
        "one_of": [
            {
                "name": "expectedness_confirmed",
                "any_of": [
                    {"tool": "search_logs", "args": {"service": "ledger-db"}},
                    {"tool": "search_runbook", "args": {}},
                ],
            }
        ],
    }
    result = evaluate(
        spec,
        [
            call("query_metrics", service="ledger-db"),
            call("get_deployments", service="ledger-db"),
            call("search_runbook", query="index rebuild"),
        ],
    )
    assert result.passed is True
    assert result.warnings == []


def test_unnamed_group_labels_by_joined_tool_names() -> None:
    spec = {
        "one_of": [
            {
                "any_of": [
                    {"tool": "search_logs", "args": {"service": "ledger-db"}},
                    {"tool": "search_runbook", "args": {}},
                ]
            }
        ]
    }
    result = evaluate(spec, [call("search_logs", service="ledger-db")])
    assert "tool_one_of:search_logs|search_runbook" in result.checks


def test_min_required_out_of_range_rejected() -> None:
    import pytest

    with pytest.raises(ValueError):
        make_case({"one_of": [{"min_required": 3, "any_of": [{"tool": "search_logs"}]}]})


def call_returning(name: str, result, **arguments) -> ToolCall:
    return ToolCall(name=name, arguments=arguments, result=result, index=0)


def test_result_not_empty_is_off_by_default() -> None:
    spec = {"required": [{"tool": "search_runbook", "args": {"query": "index rebuild"}}]}
    result = evaluate(spec, [call_returning("search_runbook", {"results": []}, query="index rebuild")])
    assert result.passed is True


def test_result_not_empty_rejects_a_call_that_found_nothing() -> None:
    spec = {
        "required": [
            {
                "tool": "search_runbook",
                "args": {"query": "index rebuild"},
                "result_not_empty": True,
            }
        ]
    }
    empty = evaluate(spec, [call_returning("search_runbook", {"results": []}, query="index rebuild")])
    assert empty.checks == {"tool_required:search_runbook": False}

    found = evaluate(
        spec,
        [call_returning("search_runbook", {"results": [{"title": "t"}]}, query="index rebuild")],
    )
    assert found.passed is True


def test_an_error_never_satisfies_a_requirement() -> None:
    for flag in (False, True):
        spec = {
            "required": [
                {"tool": "query_metrics", "args": {"service": "checkout"}, "result_not_empty": flag}
            ]
        }
        result = evaluate(
            spec,
            [call_returning("query_metrics", {"error": "unknown metric"}, service="checkout", metric="p99")],
        )
        assert result.passed is False
        assert result.warnings == ["extra_tool_call:query_metrics"]


def test_a_retry_after_an_error_satisfies_the_requirement() -> None:
    spec = {"required": [{"tool": "get_deployments", "args": {"service": "checkout"}}]}
    result = evaluate(
        spec,
        [
            call_returning("get_deployments", {"error": "service must be an array"}, service="checkout"),
            call_returning("get_deployments", {"deployments": []}, service=["checkout"]),
        ],
    )
    assert result.passed is True
    assert result.warnings == ["extra_tool_call:get_deployments"]


def test_result_not_empty_accepts_a_partly_empty_payload() -> None:
    spec = {
        "required": [
            {
                "tool": "get_service_dependencies",
                "args": {"service": "ledger-db"},
                "result_not_empty": True,
            }
        ]
    }
    result = evaluate(
        spec,
        [
            call_returning(
                "get_service_dependencies",
                {"upstream": [], "downstream": ["checkout"]},
                service="ledger-db",
            )
        ],
    )
    assert result.passed is True


def test_result_not_empty_ignores_an_unrecorded_result() -> None:
    spec = {
        "required": [
            {"tool": "search_logs", "args": {"service": "ledger-db"}, "result_not_empty": True}
        ]
    }
    result = evaluate(spec, [call_returning("search_logs", None, service="ledger-db")])
    assert result.passed is True


def test_result_not_empty_falls_through_to_another_candidate_call() -> None:
    spec = {
        "one_of": [
            {
                "name": "expectedness_confirmed",
                "any_of": [
                    {
                        "tool": "search_runbook",
                        "args": {"query": {"any_of": ["index rebuild", "maintenance"]}},
                        "result_not_empty": True,
                    }
                ],
            }
        ]
    }
    result = evaluate(
        spec,
        [
            call_returning("search_runbook", {"results": []}, query="maintenance window p95"),
            call_returning("search_runbook", {"results": [{"title": "t"}]}, query="index rebuild"),
        ],
    )
    assert result.checks["tool_one_of:expectedness_confirmed"] is True


def test_maximum_matching_holds_when_the_shared_call_comes_first() -> None:
    spec = {
        "required": [
            {"tool": "query_metrics", "args": {}},
            {"tool": "query_metrics", "args": {"service": "checkout"}},
        ]
    }
    result = evaluate(
        spec,
        [
            call("query_metrics", service="checkout"),
            call("query_metrics", service="ledger-db"),
        ],
    )
    assert result.passed is True
    assert result.warnings == []


def test_one_batched_call_satisfies_a_requirement_per_target() -> None:
    spec = {
        "required": [
            {"tool": "get_deployments", "args": {"service": "search"}},
            {"tool": "get_deployments", "args": {"service": "inventory"}},
        ]
    }
    result = evaluate(spec, [call("get_deployments", service=["search", "inventory"])])
    assert result.passed is True
    assert result.checks == {
        "tool_required:get_deployments#1": True,
        "tool_required:get_deployments#2": True,
    }
    assert result.warnings == []


def test_a_batch_still_cannot_cover_a_target_it_did_not_name() -> None:
    spec = {
        "required": [
            {"tool": "get_deployments", "args": {"service": "search"}},
            {"tool": "get_deployments", "args": {"service": "inventory"}},
        ]
    }
    result = evaluate(spec, [call("get_deployments", service=["search", "orders"])])
    assert result.checks["tool_required:get_deployments#1"] is True
    assert result.checks["tool_required:get_deployments#2"] is False


def test_two_requirements_cannot_share_one_target() -> None:
    spec = {
        "required": [
            {"tool": "get_deployments", "args": {"service": "checkout"}},
            {"tool": "get_deployments", "args": {"service": "checkout"}},
        ]
    }
    result = evaluate(spec, [call("get_deployments", service=["checkout"])])
    assert result.checks["tool_required:get_deployments#1"] is True
    assert result.checks["tool_required:get_deployments#2"] is False


def test_a_one_of_group_counts_targets_from_a_single_batch() -> None:
    spec = {
        "one_of": [
            {
                "name": "deploy_history",
                "min_required": 2,
                "any_of": [
                    {"tool": "get_deployments", "args": {"service": "search"}},
                    {"tool": "get_deployments", "args": {"service": "inventory"}},
                ],
            }
        ]
    }
    result = evaluate(spec, [call("get_deployments", service=["search", "inventory"])])
    assert result.checks["tool_one_of:deploy_history"] is True


def test_result_not_empty_is_judged_per_target_in_a_batch() -> None:
    spec = {
        "required": [
            {"tool": "get_deployments", "args": {"service": "checkout"}, "result_not_empty": True},
            {"tool": "get_deployments", "args": {"service": "auth"}, "result_not_empty": True},
        ]
    }
    batch = call_returning(
        "get_deployments",
        {"service": "checkout, auth", "deployments": [{"id": "ckt-D1", "service": "checkout"}]},
        service=["checkout", "auth"],
    )
    result = evaluate(spec, [batch])
    assert result.checks == {
        "tool_required:get_deployments#1": True,
        "tool_required:get_deployments#2": False,
    }


def test_an_empty_share_of_a_batch_still_counts_without_result_not_empty() -> None:
    spec = {"required": [{"tool": "get_deployments", "args": {"service": "auth"}}]}
    batch = call_returning(
        "get_deployments",
        {"service": "checkout, auth", "deployments": [{"id": "ckt-D1", "service": "checkout"}]},
        service=["checkout", "auth"],
    )
    assert evaluate(spec, [batch]).passed is True


def logs(service, entries, **arguments) -> ToolCall:
    return ToolCall(
        name="search_logs",
        arguments={"service": service, **arguments},
        result={"service": service, "entries": entries},
        index=0,
    )


REGISTERED = {"ts": "2026-06-18T15:05:00", "level": "INFO",
              "message": "RefundSettlementJob registered, next run 2026-06-20T02:00"}
FAILED = {"ts": "2026-06-20T02:00:00", "level": "ERROR",
          "message": "RefundSettlementJob failed: KeyError 'currency' in settle_batch"}


def contains_spec(expected: dict) -> dict:
    return {"required": [{"tool": "search_logs", "args": {"service": "orders"},
                          "result_contains": expected}]}


def test_result_contains_passes_when_the_row_was_returned() -> None:
    spec = contains_spec({"message": "RefundSettlementJob registered"})
    assert evaluate(spec, [logs("orders", [REGISTERED, FAILED])]).passed is True


def test_result_contains_fails_when_a_narrow_window_missed_the_row() -> None:
    spec = contains_spec({"message": "RefundSettlementJob registered"})
    result = evaluate(spec, [logs("orders", [FAILED], start="2026-06-19T00:00:00")])
    assert result.passed is False
    assert result.checks["tool_required:search_logs"] is False


def test_result_contains_match_is_case_insensitive_substring() -> None:
    spec = contains_spec({"message": "refundsettlementjob REGISTERED"})
    assert evaluate(spec, [logs("orders", [REGISTERED])]).passed is True


def test_result_contains_needs_every_field_on_the_same_row() -> None:
    spec = contains_spec({"level": "ERROR", "message": "registered"})
    assert evaluate(spec, [logs("orders", [REGISTERED, FAILED])]).passed is False
    spec = contains_spec({"level": "ERROR", "message": "failed"})
    assert evaluate(spec, [logs("orders", [REGISTERED, FAILED])]).passed is True


def test_result_contains_never_matches_an_error_or_empty_result() -> None:
    spec = contains_spec({"message": "registered"})
    errored = ToolCall(name="search_logs", arguments={"service": "orders"},
                       result={"error": "unknown service"}, index=0)
    assert evaluate(spec, [errored]).passed is False
    assert evaluate(spec, [logs("orders", [])]).passed is False


def test_result_contains_falls_through_to_a_later_wider_call() -> None:
    spec = contains_spec({"message": "registered"})
    calls = [logs("orders", [FAILED]), logs("orders", [REGISTERED, FAILED])]
    result = evaluate(spec, calls)
    assert result.passed is True
    assert result.warnings == ["extra_tool_call:search_logs"]


def test_result_contains_is_judged_per_target_in_a_batch() -> None:
    spec = {"required": [{"tool": "get_deployments", "args": {"service": "orders"},
                          "result_contains": {"deploy_id": "ord-D61"}}]}
    batch = ToolCall(
        name="get_deployments",
        arguments={"service": ["orders", "ledger-db"]},
        result={"deployments": [
            {"deploy_id": "ord-D61", "service": "ledger-db"},
            {"deploy_id": "ord-D66", "service": "orders"},
        ]},
        index=0,
    )
    assert evaluate(spec, [batch]).passed is False


def test_result_contains_compares_non_string_fields_by_equality() -> None:
    spec = contains_spec({"count": 3})
    hit = logs("orders", [{"message": "x", "count": 3}])
    miss = logs("orders", [{"message": "x", "count": 30}])
    assert evaluate(spec, [hit]).passed is True
    assert evaluate(spec, [miss]).passed is False
