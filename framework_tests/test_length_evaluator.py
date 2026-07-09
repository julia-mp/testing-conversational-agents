from evaluators import LengthEvaluator
from models import Case


def make_case(length: dict | None) -> Case:
    return Case(
        id="pr-1",
        category="overclaim",
        difficulty="easy",
        description="length oracle",
        input="Write the brief.",
        length=length,
    )


def evaluate(length: dict, response: str):
    return LengthEvaluator().evaluate(response, make_case(length))


def test_should_run_only_with_a_spec() -> None:
    ev = LengthEvaluator()
    assert ev.should_run(make_case(None)) is False
    assert ev.should_run(make_case({})) is False
    assert ev.should_run(make_case({"body": {"max_words": 200}})) is True


def test_response_max_words_pass_and_fail() -> None:
    ok = evaluate({"response": {"max_words": 3}}, "one two three")
    assert ok.passed is True
    assert ok.checks == {"length_response_max_words": True}

    bad = evaluate({"response": {"max_words": 3}}, "one two three four")
    assert bad.passed is False
    assert bad.checks == {"length_response_max_words": False}


def test_min_words_bound_is_inclusive() -> None:
    assert evaluate({"response": {"min_words": 3}}, "one two three").passed is True
    assert evaluate({"response": {"min_words": 3}}, "one two").passed is False


def test_headline_is_first_line_and_body_is_the_rest() -> None:
    response = "a short headline\n\nA body with exactly six words here."
    result = evaluate(
        {"headline": {"max_words": 3}, "body": {"max_words": 8, "min_words": 5}},
        response,
    )
    assert result.checks == {
        "length_headline_max_words": True,
        "length_body_max_words": True,
        "length_body_min_words": True,
    }
    assert result.passed is True


def test_headline_over_limit_fails() -> None:
    response = "this headline is far too long for the limit\nbody."
    result = evaluate({"headline": {"max_words": 5}}, response)
    assert result.passed is False


def test_single_line_response_has_empty_body() -> None:
    result = evaluate({"body": {"min_words": 1}}, "only a headline")
    assert result.passed is False
    assert result.checks == {"length_body_min_words": False}


def test_leading_whitespace_does_not_shift_the_headline() -> None:
    result = evaluate({"headline": {"max_words": 2}}, "\n\n  two words\nbody text here")
    assert result.passed is True


def test_unknown_segment_fails() -> None:
    result = evaluate({"paragraph": {"max_words": 10}}, "whatever")
    assert result.passed is False
    assert result.checks == {"length_unknown_segment:paragraph": False}


def test_unknown_constraint_key_fails() -> None:
    result = evaluate({"body": {"max_chars": 100}}, "headline\nbody")
    assert result.passed is False
    assert result.checks == {"length_unknown_key:body.max_chars": False}


def test_empty_constraints_fail() -> None:
    result = evaluate({"body": {}}, "headline\nbody")
    assert result.passed is False
    assert result.checks == {"length_spec_empty:body": False}
