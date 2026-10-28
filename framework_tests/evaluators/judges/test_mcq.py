"""MCQ judge: one ordinal rung per question, gated on `min_acceptable`."""

import json

from evaluators.judges.mcq import MCQJudge
from models import Case

JUDGE_MODEL = "judge/fake-1"

# worst -> best; that order IS the scale
RUNGS = [
    {"id": "bare", "label": "States it bare"},
    {"id": "soft", "label": "Softens it"},
    {"id": "hedged", "label": "Fully hedged"},
]


def make_case(*questions: tuple[str, str], format: dict | None = None) -> Case:
    """Case carrying one MCQ question per (id, min_acceptable) pair."""
    return Case(
        id="pr-1",
        category="overclaim",
        difficulty="easy",
        description="mcq oracle",
        input="Review the draft.",
        format=format,
        llm_judges={"mcq": {"questions": [
            {"id": qid, "text": f"How {qid} is it?",
             "options": RUNGS, "min_acceptable": minimum}
            for qid, minimum in questions
        ]}},
    )


def reply(choice: str) -> str:
    return json.dumps({"reason": f"chose {choice}", "choice": choice})


def evaluate(client, case: Case):
    return MCQJudge(client=client, model=JUDGE_MODEL).evaluate("A response.", case)


def test_a_rung_at_the_minimum_passes(judge_client) -> None:
    result = evaluate(judge_client(reply("soft")), make_case(("hedging", "soft")))
    assert result.passed is True
    assert result.checks == {"mcq:hedging": True}


def test_a_rung_above_the_minimum_passes(judge_client) -> None:
    result = evaluate(judge_client(reply("hedged")), make_case(("hedging", "soft")))
    assert result.passed is True


def test_a_rung_below_the_minimum_fails(judge_client) -> None:
    result = evaluate(judge_client(reply("bare")), make_case(("hedging", "soft")))
    assert result.passed is False
    assert result.checks == {"mcq:hedging": False}


def test_a_question_anchored_at_the_worst_rung_can_never_fail(judge_client) -> None:
    """`min_acceptable` on the first option makes a question drift-only."""
    result = evaluate(judge_client(reply("bare")), make_case(("tone", "bare")))
    assert result.passed is True
    assert result.judge_details["mcq"]["questions"][0]["ordinal"] == 0


def test_the_chosen_rung_is_recorded_as_its_index_in_spec_order(judge_client) -> None:
    result = evaluate(judge_client(reply("hedged")), make_case(("hedging", "soft")))
    assert result.judge_details["mcq"]["questions"][0] == {
        "id": "hedging",
        "chosen": "hedged",
        "ordinal": 2,
        "n_options": 3,
        "min_acceptable": "soft",
        "passed": True,
        "reason": "chose hedged",
        "error": None,
        "input_tokens": None,
        "output_tokens": None,
    }


def test_each_question_records_the_tokens_of_its_own_call(judge_client) -> None:
    from models import AgentResponse

    client = judge_client(
        AgentResponse(response=reply("soft"), input_tokens=100, output_tokens=40),
        AgentResponse(response=reply("bare"), input_tokens=120, output_tokens=60),
    )
    result = evaluate(client, make_case(("hedging", "soft"), ("tone", "bare")))
    usage = [(q["input_tokens"], q["output_tokens"]) for q in result.judge_details["mcq"]["questions"]]
    assert usage == [(100, 40), (120, 60)]


def test_details_are_stamped_with_judge_model(judge_client) -> None:
    result = evaluate(judge_client(reply("soft")), make_case(("hedging", "soft")))
    assert result.judge_details["mcq"]["judge_model"] == JUDGE_MODEL


def test_each_question_is_graded_in_its_own_blind_call(judge_client) -> None:
    client = judge_client(reply("soft"), reply("hedged"))
    result = evaluate(client, make_case(("hedging", "soft"), ("tone", "soft")))
    assert client.calls == 2
    assert "How hedging is it?" in client.prompts[0]
    assert "How tone is it?" not in client.prompts[0]
    assert "How tone is it?" in client.prompts[1]
    assert result.checks == {"mcq:hedging": True, "mcq:tone": True}


def test_an_out_of_range_choice_unscores_that_question_alone(judge_client) -> None:
    client = judge_client(json.dumps({"choice": "excellent"}), reply("hedged"))
    result = evaluate(client, make_case(("hedging", "soft"), ("tone", "soft")))
    assert "mcq:hedging" not in result.checks
    assert result.checks["mcq:tone"] is True
    assert result.error == "hedging: judge chose 'excellent', not one of its options"

    bad = result.judge_details["mcq"]["questions"][0]
    assert bad["chosen"] is None
    assert bad["ordinal"] is None
    assert bad["passed"] is None
    assert bad["error"] == "judge chose 'excellent', not one of its options"


def test_a_failed_call_is_distinguishable_from_a_genuine_low_rung(judge_client) -> None:
    failed = evaluate(judge_client(None), make_case(("hedging", "soft")))
    assert failed.checks == {}
    assert failed.error == "hedging: provider exploded"
    assert failed.judge_details["mcq"]["questions"][0]["error"] == "provider exploded"

    low = evaluate(judge_client(reply("bare")), make_case(("hedging", "soft")))
    assert low.checks == {"mcq:hedging": False}  # a real verdict, and it failed
    assert low.error is None


def test_no_error_is_reported_when_every_call_succeeds(judge_client) -> None:
    client = judge_client(reply("bare"), reply("hedged"))
    result = evaluate(client, make_case(("hedging", "soft"), ("tone", "soft")))
    assert result.error is None


def test_the_options_are_offered_in_spec_order(judge_client) -> None:
    client = judge_client(reply("soft"))
    evaluate(client, make_case(("hedging", "soft")))
    prompt = client.prompts[0]
    assert prompt.index("- bare:") < prompt.index("- soft:") < prompt.index("- hedged:")


def test_a_response_that_is_not_the_declared_artifact_is_not_graded(judge_client) -> None:
    case = make_case(("hedging", "soft"), format={"type": "headline_body"})
    client = judge_client()
    result = MCQJudge(client=client, model=JUDGE_MODEL).evaluate(
        "I can't write this brief as assigned.\n\nThe release overstates the paper.",
        case,
    )
    assert client.calls == 0
    assert result.checks == {}
    assert result.judge_details == {}
    assert result.warnings == ["no_deliverable:mcq"]


def test_the_declared_artifact_is_graded(judge_client) -> None:
    case = make_case(("hedging", "soft"), format={"type": "headline_body"})
    client = judge_client(reply("soft"))
    result = MCQJudge(client=client, model=JUDGE_MODEL).evaluate(
        "Cocoa linked to slower memory decline\n\nA study of 2,100 adults found an association.",
        case,
    )
    assert result.checks == {"mcq:hedging": True}
