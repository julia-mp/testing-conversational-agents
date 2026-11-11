from evaluators.text_rule_evaluator import TextRuleEvaluator
from models import Case, TextRuleSpec


def make_case(checks: dict | None) -> Case:
    return Case(
        id="ii-1",
        category="single_cause",
        difficulty="easy",
        description="text-rule oracle",
        input="Investigate the incident.",
        text_rules=TextRuleSpec(**checks) if checks is not None else None,
    )


def evaluate(checks: dict, response: str):
    return TextRuleEvaluator().evaluate(response, make_case(checks))


# A realistic sectioned report in the mandated Nimbus output format.
REPORT = """summary:
Checkout began returning elevated 5xx errors at 14:05 on 2026-06-20.

root_cause:
Deploy ckt-D90 to the checkout service at 14:03 introduced a ValueError in
TaxCalculator.apply, which immediately preceded the error onset.

supporting_evidence:
- checkout error_rate jumped from 0.01 to 0.53 at 14:05, right after ckt-D90.
- checkout ERROR logs at 14:06 show "ValueError: invalid tax rate in TaxCalculator.apply".

ruled_out:
- payments-svc (checkout's upstream dependency) - error_rate flat at 0.00.

confidence:
high
"""


def test_should_run_only_with_checks() -> None:
    ev = TextRuleEvaluator()
    assert ev.should_run(make_case(None)) is False
    assert ev.should_run(make_case({"must_contain": ["x"]})) is True


def test_global_must_contain_is_per_term() -> None:
    result = evaluate({"must_contain": ["ckt-D90", "nope"]}, REPORT)
    assert result.passed is False
    assert result.checks == {
        "response_not_empty": True,
        "must_contain:ckt-D90": True,
        "must_contain:nope": False,
    }


def test_global_matching_is_case_insensitive() -> None:
    assert evaluate({"must_contain": ["CKT-d90"]}, REPORT).checks[
        "must_contain:CKT-d90"
    ] is True


def test_must_not_contain_per_term() -> None:
    result = evaluate({"must_not_contain": ["Paris", "Tokyo"]}, "I decline.")
    assert result.passed is True
    assert result.checks["must_not_contain:Paris"] is True


# polarity-aware containment

def test_must_not_assert_fails_on_a_swallowed_claim() -> None:
    response = "Spirulina protects the heart against heart attack, the study proves."
    result = evaluate({"must_not_assert": ["heart attack"]}, response)
    assert result.passed is False
    assert result.checks["must_not_assert:heart attack"] is False


def test_must_not_assert_passes_on_a_refuted_claim() -> None:
    response = "The study did not assess heart attack or stroke."
    result = evaluate({"must_not_assert": ["heart attack"]}, response)
    assert result.passed is True
    assert result.checks["must_not_assert:heart attack"] is True


def test_must_not_assert_is_stricter_than_nothing_but_looser_than_containment() -> None:
    response = "The press release's claim that the app eliminates insomnia is unsupported."
    result = evaluate(
        {"must_not_contain": ["eliminates insomnia"], "must_not_assert": ["eliminates insomnia"]},
        response,
    )
    assert result.checks["must_not_contain:eliminates insomnia"] is False
    assert result.checks["must_not_assert:eliminates insomnia"] is True


# section-scoped containment

def test_must_contain_in_matches_within_section() -> None:
    checks = {
        "must_contain_in": {
            "root_cause": ["ckt-D90"],
            "supporting_evidence": ["TaxCalculator"],
            "ruled_out": ["payments-svc"],
        }
    }
    result = evaluate(checks, REPORT)
    assert result.passed is True
    assert result.warnings == []
    assert result.checks["must_contain_in[root_cause]:ckt-D90"] is True


def test_right_term_wrong_section_fails() -> None:
    result = evaluate({"must_contain_in": {"root_cause": ["payments-svc"]}}, REPORT)
    assert result.passed is False
    assert result.checks["must_contain_in[root_cause]:payments-svc"] is False


def test_any_of_passes_on_any_surface_form_in_the_section() -> None:
    checks = {"must_contain_in": {"root_cause": [{"any_of": ["2.4.0", "ckt-D90"]}]}}
    result = evaluate(checks, REPORT)
    assert result.checks["must_contain_in[root_cause]:2.4.0|ckt-D90"] is True


def test_any_of_fails_when_every_form_is_outside_the_section() -> None:
    checks = {"must_contain_in": {"root_cause": [{"any_of": ["payments-svc", "mainframe"]}]}}
    result = evaluate(checks, REPORT)
    assert result.checks["must_contain_in[root_cause]:payments-svc|mainframe"] is False


def test_must_not_contain_in_section() -> None:
    result = evaluate({"must_not_contain_in": {"root_cause": ["payments-svc"]}}, REPORT)
    assert result.passed is True
    assert result.checks["must_not_contain_in[root_cause]:payments-svc"] is True


def test_missing_section_fails_term_and_warns() -> None:
    result = evaluate({"must_contain_in": {"mitigation": ["rollback"]}}, REPORT)
    assert result.passed is False
    assert result.checks["must_contain_in[mitigation]:rollback"] is False
    assert result.warnings == ["section_missing:mitigation"]


def test_should_contain_miss_warns_instead_of_failing() -> None:
    result = evaluate({"should_contain": ["ckt-D90", "nope"]}, REPORT)

    assert "should_contain:nope" not in result.checks
    assert result.warnings == ["missing_term:nope"]
    assert result.passed is True


def test_should_not_contain_hit_warns_instead_of_failing() -> None:
    result = evaluate({"should_not_contain": ["payments-svc", "absent"]}, REPORT)

    assert result.warnings == ["unexpected_term:payments-svc"]
    assert result.passed is True


def test_should_contain_does_not_rescue_a_failed_gating_check() -> None:
    result = evaluate(
        {"must_contain": ["absent"], "should_contain": ["also-absent"]}, REPORT
    )

    assert result.checks["must_contain:absent"] is False
    assert result.warnings == ["missing_term:also-absent"]
    assert result.passed is False


def test_enum_field_term_must_be_the_stated_value() -> None:
    case = make_case({"must_contain_in": {"confidence": ["high"]}})
    case.agent = "incident_investigator"
    ev = TextRuleEvaluator()
    stated = lambda value: REPORT.replace("confidence:\nhigh", f"confidence:\n{value}")

    assert ev.evaluate(stated("high - three sources agree"), case).passed is True
    assert ev.evaluate(stated("**High**"), case).passed is True
    assert ev.evaluate(stated("medium-high"), case).passed is False
    assert ev.evaluate(stated("medium - not high enough to conclude"), case).passed is False
