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


def test_no_tool_calls_is_zero_not_absent() -> None:
    # The run really did call nothing - that is data, unlike an inapplicable
    # measure, which is omitted entirely.
    measures = derive(record(tool_calls=[]), None)
    assert measures["n_tool_calls"] == 0
    assert measures["tool_sequence"] == []


def test_outcome_measures_name_the_failures() -> None:
    measures = derive(
        record(
            checks={"must_contain:x": True, "must_contain:y": False, "code_compiles": False},
            warnings=["extra_tool_call:search_logs"],
            evaluator_checks={
                "ContainmentEvaluator": {"must_contain:x": True, "must_contain:y": False},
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
        "ContainmentEvaluator": False,
        "CodeEvaluator": False,
    }


def test_no_spec_omits_structural_measures_entirely() -> None:
    # An agent without a measures spec must get no field columns at all - a
    # zero here would read as "produced no fields".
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
    # mitigation is legitimately omitted for a resolved incident.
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


def test_unexpected_fields_are_counted() -> None:
    measures = derive(record(response=REPORT + "\ntimeline:\n14:03 deploy\n"), SPEC)
    assert measures["n_unexpected_fields"] == 1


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


def test_judge_slot_present_but_empty() -> None:
    assert derive(record(), None)["judge_scores"] == {}


def test_add_measures_does_not_mutate_input() -> None:
    records = [record()]
    enriched = add_measures(records, SPEC)
    assert "response_words" in enriched[0]
    assert "response_words" not in records[0]
