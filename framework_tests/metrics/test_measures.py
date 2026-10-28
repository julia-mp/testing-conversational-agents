from pydantic import ValidationError
from pytest import raises

from metrics.measures import add_measures, derive
from models import MeasuresSpec

SPEC = MeasuresSpec(
    fields=["summary", "root_cause", "supporting_evidence", "ruled_out", "confidence"],
    conditional=["mitigation"],
    enums={"confidence": ["high", "medium", "low", "inconclusive"]},
)

REPORT = """summary:
Checkout returned elevated 5xx errors from 14:05.

root_cause:
Deploy ckt-D90 introduced a ValueError in TaxCalculator.apply.

supporting_evidence:
- error_rate jumped from 0.01 to 0.53 at 14:05.

ruled_out:
- payments-svc - error_rate flat at 0.00.

confidence:
high
"""


def record(**overrides) -> dict:
    base = {
        "response": REPORT,
        "tool_calls": [],
        "checks": {"a": True, "b": True},
        "warnings": [],
        "evaluator_checks": {},
    }
    return {**base, **overrides}


def test_verbosity_counts() -> None:
    measures = derive(record(response="one two three\nfour"), None)
    assert measures["response_words"] == 4
    assert measures["n_lines"] == 2
    assert measures["response_chars"] == len("one two three\nfour")


def test_tool_measures_preserve_order_and_count_repeats() -> None:
    calls = [
        {"name": "query_metrics", "arguments": {}},
        {"name": "search_logs", "arguments": {}},
        {"name": "query_metrics", "arguments": {}},
    ]
    measures = derive(record(tool_calls=calls), None)
    assert measures["n_tool_calls"] == 3
    assert measures["n_distinct_tools"] == 2
    assert measures["tool_sequence"] == ["query_metrics", "search_logs", "query_metrics"]


def test_tool_errors_are_counted_and_empty_results_are_not() -> None:
    calls = [
        {"name": "query_metrics", "arguments": {"metric": "p99"}, "result": {"error": "unknown metric"}},
        {"name": "get_deployments", "arguments": {"service": ["checkout"]}, "result": {"deployments": []}},
        {"name": "list_services", "arguments": {}, "result": {"services": ["checkout"]}},
    ]
    assert derive(record(tool_calls=calls), None)["n_tool_errors"] == 1


def test_redundant_calls_count_exact_repeats_only() -> None:
    calls = [
        {"name": "search_logs", "arguments": {"service": "checkout", "q": "5xx"}},
        {"name": "search_logs", "arguments": {"q": "5xx", "service": "checkout"}},
        {"name": "search_logs", "arguments": {"service": "orders", "q": "5xx"}},
        {"name": "search_logs", "arguments": {"service": "checkout", "q": "5xx"}},
    ]
    assert derive(record(tool_calls=calls), None)["n_redundant_calls"] == 2


def test_no_tool_calls_is_zero_not_absent() -> None:
    measures = derive(record(tool_calls=[]), None)
    assert measures["n_tool_calls"] == 0
    assert measures["n_tool_errors"] == 0
    assert measures["n_redundant_calls"] == 0
    assert measures["tool_sequence"] == []


def test_outcome_measures_name_the_failures() -> None:
    measures = derive(
        record(
            checks={"must_contain:x": True, "must_contain:y": False, "code_compiles": False},
            warnings=["extra_tool_call:search_logs"],
            evaluator_checks={
                "TextRuleEvaluator": {"must_contain:x": True, "must_contain:y": False},
                "CodeEvaluator": {"code_compiles": False},
            },
        ),
        None,
    )
    assert measures["n_checks"] == 3
    assert measures["n_failed_checks"] == 2
    assert measures["failed_check_names"] == ["code_compiles", "must_contain:y"]
    assert measures["n_warnings"] == 1
    assert measures["evaluator_passed"] == {
        "TextRuleEvaluator": False,
        "CodeEvaluator": False,
    }


def test_no_spec_omits_structural_measures_entirely() -> None:
    measures = derive(record(), None)
    assert "field_coverage" not in measures
    assert "fields_present" not in measures
    assert "enum_confidence" not in measures


def test_field_coverage_over_required_fields() -> None:
    measures = derive(record(), SPEC)
    assert measures["n_fields_present"] == 5
    assert measures["field_coverage"] == 1.0
    assert "mitigation" not in measures["fields_present"]


def test_conditional_field_absence_does_not_reduce_coverage() -> None:
    assert derive(record(), SPEC)["field_coverage"] == 1.0
    assert derive(record(), SPEC)["conditional_fields_present"] == []

    with_mitigation = REPORT + "\nmitigation:\nRoll back ckt-D90.\n"
    measures = derive(record(response=with_mitigation), SPEC)
    assert measures["conditional_fields_present"] == ["mitigation"]
    assert measures["field_coverage"] == 1.0


def test_missing_required_field_lowers_coverage() -> None:
    without_ruled_out = REPORT.replace(
        "ruled_out:\n- payments-svc - error_rate flat at 0.00.\n", ""
    )
    measures = derive(record(response=without_ruled_out), SPEC)
    assert measures["field_coverage"] == 0.8
    assert "ruled_out" not in measures["fields_present"]


def test_a_label_outside_the_vocabulary_is_body_not_a_section() -> None:
    measures = derive(record(response=REPORT + "\ntimeline:\n14:03 deploy\n"), SPEC)
    assert measures["field_coverage"] == 1.0
    assert "timeline" not in measures["fields_present"]


def test_a_phantom_header_does_not_truncate_the_section_above_it() -> None:
    wrapped = REPORT.replace(
        "- payments-svc - error_rate flat at 0.00.",
        "- checkout - serves inventory reads from a local\n"
        "  cache: error_rate flat at 0.01.\n"
        "- payments-svc - error_rate flat at 0.00.",
    )
    measures = derive(record(response=wrapped), SPEC)
    assert measures["field_coverage"] == 1.0
    assert measures["enum_confidence"] == "high"


def test_enum_value_extracted_from_its_own_field() -> None:
    assert derive(record(), SPEC)["enum_confidence"] == "high"


def test_enum_resolves_by_position_not_declaration_order() -> None:
    body = REPORT.replace(
        "confidence:\nhigh\n",
        "confidence:\nmedium - suggestive, not high enough to be conclusive\n",
    )
    assert derive(record(response=body), SPEC)["enum_confidence"] == "medium"


def test_enum_is_none_when_field_missing_or_unrecognised() -> None:
    without_confidence = REPORT.replace("confidence:\nhigh\n", "")
    assert derive(record(response=without_confidence), SPEC)["enum_confidence"] is None

    unrecognised = REPORT.replace("confidence:\nhigh\n", "confidence:\nfairly sure\n")
    assert derive(record(response=unrecognised), SPEC)["enum_confidence"] is None


def test_judge_slots_are_empty_without_judge_details() -> None:
    measures = derive(record(), None)
    assert measures["judge_scores"] == {"mcq": {}, "checkeval": {}}
    assert measures["judge_misses"] == {
        "mcq": [],
        "checkeval": [],
        "stepped_aside": [],
        "call_failed": [],
    }


def test_judge_rungs_are_extracted_nested() -> None:
    measures = derive(
        record(
            judge_details={
                "mcq": {
                    "judge_model": "j",
                    "questions": [
                        {"id": "engagement", "ordinal": 2, "n_options": 5},
                    ],
                }
            }
        ),
        None,
    )
    assert measures["judge_scores"]["mcq"] == {
        "engagement": {"ordinal": 2, "n_options": 5}
    }


def test_add_measures_does_not_mutate_input() -> None:
    records = [record()]
    enriched = add_measures(records, SPEC)
    assert "response_words" in enriched[0]
    assert "response_words" not in records[0]


# shaped specs

SHAPED = MeasuresSpec(
    shapes={
        "explanation": {
            "fields": ["summary", "root_cause", "supporting_evidence", "confidence"],
            "conditional": ["mitigation"],
        },
        "service_set": {
            "fields": ["summary", "affected_services", "cleared_services", "confidence"],
        },
    },
    by_request_type={"open_diagnosis": "explanation", "blast_radius": "service_set"},
    enums={"confidence": ["high", "medium", "low", "inconclusive"]},
)

SET_ANSWER = """summary:
inventory is saturated and is taking search down with it.

affected_services:
- inventory - error_rate rose to 0.22 at 09:30.

cleared_services:
- ledger-db - flat across the window.

confidence:
high
"""


def test_shape_is_selected_by_request_type() -> None:
    measures = derive(record(response=SET_ANSWER, request_type="blast_radius"), SHAPED)
    assert measures["shape_expected"] == "service_set"
    assert measures["field_coverage"] == 1.0


def test_shape_mismatch_is_recorded_not_rewarded() -> None:
    measures = derive(record(response=REPORT, request_type="blast_radius"), SHAPED)
    assert measures["shape_expected"] == "service_set"
    assert measures["shape_emitted"] == "explanation"
    assert measures["shape_match"] is False
    assert measures["field_coverage"] == 0.5  # summary + confidence only


def test_shape_match_when_expected_shape_delivered() -> None:
    measures = derive(record(response=REPORT, request_type="open_diagnosis"), SHAPED)
    assert measures["shape_emitted"] == "explanation"
    assert measures["shape_match"] is True


def test_unmapped_request_type_gets_no_field_columns() -> None:
    measures = derive(record(response=REPORT, request_type="triage"), SHAPED)
    assert "field_coverage" not in measures
    assert "shape_expected" not in measures
    assert "enum_confidence" not in measures


def test_shared_fields_do_not_decide_the_emitted_shape() -> None:
    bare = "summary:\nSomething broke.\n\nconfidence:\nlow\n"
    measures = derive(record(response=bare, request_type="open_diagnosis"), SHAPED)
    assert measures["shape_emitted"] is None
    assert measures["shape_match"] is False


def test_flat_spec_ignores_request_type() -> None:
    measures = derive(record(request_type="blast_radius"), SPEC)
    assert measures["field_coverage"] == 1.0
    assert "shape_expected" not in measures


def test_spec_rejects_mixing_flat_and_shaped_forms() -> None:
    with raises(ValidationError, match="flat or shaped"):
        MeasuresSpec(fields=["summary"], shapes={"a": {"fields": ["summary"]}})


def test_spec_rejects_mapping_to_an_undeclared_shape() -> None:
    with raises(ValidationError, match="undeclared shape"):
        MeasuresSpec(
            shapes={"explanation": {"fields": ["summary"]}},
            by_request_type={"triage": "ranking"},
        )
