from evaluators.containment_evaluator import ContainmentEvaluator, _split_sections
from models import Case, DeterministicChecks


def make_case(checks: dict | None) -> Case:
    return Case(
        id="ii-1",
        category="single_cause",
        difficulty="easy",
        description="containment oracle",
        input="Investigate the incident.",
        checks=DeterministicChecks(**checks) if checks is not None else None,
    )


def evaluate(checks: dict, response: str):
    return ContainmentEvaluator().evaluate(response, make_case(checks))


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
    ev = ContainmentEvaluator()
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


# --- section splitter ------------------------------------------------------


def test_split_sections_bounds_bodies_on_headers() -> None:
    sections = _split_sections(REPORT)
    assert set(sections) == {
        "summary",
        "root_cause",
        "supporting_evidence",
        "ruled_out",
        "confidence",
    }
    # The root_cause body stops before supporting_evidence.
    assert "ckt-D90" in sections["root_cause"]
    assert "error_rate jumped" not in sections["root_cause"]


def test_clock_time_is_not_a_header() -> None:
    # "14:03" and "14:05" must not be mistaken for section headers - their
    # colon is followed by a digit, so the prose line stays inside root_cause.
    sections = _split_sections(REPORT)
    assert "14:03" not in sections  # not promoted to its own section
    assert "14:03" in sections["root_cause"]


def test_bullet_with_colon_is_not_a_header() -> None:
    # "- payments-svc (...)" and the quoted "ValueError:" live in bodies, not
    # as new sections, because a header label cannot start with a dash.
    sections = _split_sections(REPORT)
    assert "payments-svc" not in sections
    assert "payments-svc" in sections["ruled_out"]
    assert "TaxCalculator" in sections["supporting_evidence"]


def test_inline_body_after_header_is_captured() -> None:
    sections = _split_sections("root_cause: Deploy ckt-D90 was the cause.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_header_label_is_normalized() -> None:
    sections = _split_sections("Root Cause:\nDeploy ckt-D90.\n")
    assert "root_cause" in sections


# --- section-scoped containment --------------------------------------------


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
    # payments-svc appears in the report, but not in root_cause - a flat
    # must_contain would pass; the section-scoped check correctly fails.
    result = evaluate({"must_contain_in": {"root_cause": ["payments-svc"]}}, REPORT)
    assert result.passed is False
    assert result.checks["must_contain_in[root_cause]:payments-svc"] is False


def test_must_not_contain_in_section() -> None:
    result = evaluate({"must_not_contain_in": {"root_cause": ["payments-svc"]}}, REPORT)
    assert result.passed is True
    assert result.checks["must_not_contain_in[root_cause]:payments-svc"] is True


def test_missing_section_fails_term_and_warns() -> None:
    result = evaluate({"must_contain_in": {"mitigation": ["rollback"]}}, REPORT)
    assert result.passed is False
    assert result.checks["must_contain_in[mitigation]:rollback"] is False
    assert result.warnings == ["section_missing:mitigation"]
