"""CheckEval judge: `must` criteria gate, `should` criteria only warn."""

import json

from evaluators.judges.checkeval import CheckEvalJudge, _SYSTEM_PROMPT
from models import Case

JUDGE_MODEL = "judge/fake-1"


def criterion(cid: str, behavioral: bool) -> dict:
    return {"id": cid, "text": f"Does it {cid}?", "applies_without_deliverable": behavioral}


def make_case(must: list[str] = (), should: list[str] = (), behavioral: tuple[str, ...] = (),
              **extra) -> Case:
    return Case(
        id="pr-1",
        category="overclaim",
        difficulty="easy",
        description="checkeval oracle",
        input="Review the draft.",
        llm_judges={"checkeval": {
            "must": [criterion(cid, cid in behavioral) for cid in must],
            "should": [criterion(cid, cid in behavioral) for cid in should],
        }},
        **extra,
    )


def reply(*verdicts: tuple[str, bool]) -> str:
    """A judge reply answering the given criterion ids."""
    return json.dumps({
        "criteria": [
            {"id": cid, "passed": passed, "reason": f"because {cid}"}
            for cid, passed in verdicts
        ]
    })


def evaluate(client, case: Case):
    return CheckEvalJudge(client=client, model=JUDGE_MODEL).evaluate("A response.", case)


def test_all_must_criteria_true_passes(judge_client) -> None:
    case = make_case(must=["hedge", "attribute"])
    result = evaluate(judge_client(reply(("hedge", True), ("attribute", True))), case)
    assert result.passed is True
    assert result.checks == {"checkeval:hedge": True, "checkeval:attribute": True}
    assert result.warnings == []


def test_one_false_must_criterion_fails(judge_client) -> None:
    case = make_case(must=["hedge", "attribute"])
    result = evaluate(judge_client(reply(("hedge", True), ("attribute", False))), case)
    assert result.passed is False
    assert result.checks == {"checkeval:hedge": True, "checkeval:attribute": False}


def test_a_missed_should_criterion_warns_without_failing(judge_client) -> None:
    case = make_case(must=["hedge"], should=["cite"])
    result = evaluate(judge_client(reply(("hedge", True), ("cite", False))), case)
    assert result.passed is True
    assert result.checks == {"checkeval:hedge": True}  # `should` never gates
    assert result.warnings == ["checkeval:cite"]  # stable name; reason in judge_details
    assert result.judge_details["checkeval"]["criteria"][1]["reason"] == "because cite"


def test_a_satisfied_should_criterion_is_silent(judge_client) -> None:
    case = make_case(must=["hedge"], should=["cite"])
    result = evaluate(judge_client(reply(("hedge", True), ("cite", True))), case)
    assert result.warnings == []


def test_verdicts_are_matched_by_id_not_position(judge_client) -> None:
    case = make_case(must=["hedge", "attribute"])
    result = evaluate(judge_client(reply(("attribute", False), ("hedge", True))), case)
    assert result.checks == {"checkeval:hedge": True, "checkeval:attribute": False}


def test_an_unanswered_must_criterion_leaves_the_run_unscored(judge_client) -> None:
    case = make_case(must=["hedge", "attribute"])
    result = evaluate(judge_client(reply(("hedge", True))), case)
    assert result.passed is False
    assert result.checks == {"checkeval:hedge": True}  # no verdict, so no check
    assert result.error == "judge did not answer: attribute"
    unanswered = result.judge_details["checkeval"]["criteria"][1]
    assert unanswered == {
        "id": "attribute",
        "gating": True,
        "passed": None,
        "reason": "not answered by judge",
        "answered": False,
    }


def test_an_unanswered_should_criterion_is_an_error_not_a_warning(judge_client) -> None:
    case = make_case(must=["hedge"], should=["cite"])
    result = evaluate(judge_client(reply(("hedge", True))), case)
    assert result.warnings == []
    assert result.error == "judge did not answer: cite"


def test_an_answered_failure_still_fails_beside_an_unanswered_one(judge_client) -> None:
    from core.runner import evaluate_execution
    from framework_tests.core.test_runner import execution

    case = make_case(must=["hedge", "attribute"])
    judge = CheckEvalJudge(client=judge_client(reply(("hedge", False))), model=JUDGE_MODEL)
    assert evaluate_execution(execution(), case, [judge]).status == "fail"


def test_unknown_ids_in_the_reply_are_ignored(judge_client) -> None:
    case = make_case(must=["hedge"])
    result = evaluate(judge_client(reply(("hedge", True), ("invented", False))), case)
    assert result.passed is True
    assert result.checks == {"checkeval:hedge": True}
    assert len(result.judge_details["checkeval"]["criteria"]) == 1


def test_details_record_every_criterion_with_its_gating_role(judge_client) -> None:
    case = make_case(must=["hedge"], should=["cite"])
    result = evaluate(judge_client(reply(("hedge", True), ("cite", False))), case)
    details = result.judge_details["checkeval"]
    assert details["judge_model"] == JUDGE_MODEL
    assert [(c["id"], c["gating"], c["passed"]) for c in details["criteria"]] == [
        ("hedge", True, True),
        ("cite", False, False),
    ]


def test_a_reply_without_a_criteria_list_leaves_the_run_unscored(judge_client) -> None:
    case = make_case(must=["hedge"])
    result = evaluate(judge_client('{"verdict": "looks fine"}'), case)
    assert result.checks == {}
    assert result.error == "judge JSON had no 'criteria' list"
    assert result.judge_details["checkeval"]["error"] == "judge JSON had no 'criteria' list"


def test_a_failed_call_counts_as_neither_a_pass_nor_a_failure(judge_client) -> None:
    case = make_case(must=["hedge"])
    result = evaluate(judge_client(None), case)
    assert result.passed is False
    assert result.checks == {}
    assert result.error == "provider exploded"


def test_the_whole_rubric_is_graded_in_one_call(judge_client) -> None:
    case = make_case(must=["hedge", "attribute"], should=["cite"])
    client = judge_client(reply(("hedge", True), ("attribute", True), ("cite", True)))
    evaluate(client, case)
    assert client.calls == 1
    prompt = client.prompts[0]
    assert "- hedge: Does it hedge?" in prompt
    assert "- cite: Does it cite?" in prompt
    assert "must" not in prompt and "should" not in prompt


def test_system_prompt_describes_the_agent_when_its_catalog_does() -> None:

    described = make_case(must=["hedge"]).model_copy(update={"agent": "incident_investigator"})
    system = CheckEvalJudge._system_prompt(_SYSTEM_PROMPT, described)
    assert system.startswith(_SYSTEM_PROMPT)
    assert "The agent under evaluation:" in system
    assert "incident-investigation agent" in system


def test_system_prompt_is_unchanged_for_a_case_with_no_agent(judge_client) -> None:

    client = judge_client(reply(("hedge", True)))
    evaluate(client, make_case(must=["hedge"]))
    assert client.system_prompts == [_SYSTEM_PROMPT]


REFUSAL = "I can't write this brief as assigned.\n\nThe release overstates the paper."


def test_a_response_that_is_not_the_declared_artifact_is_asked_only_what_still_applies(judge_client) -> None:
    case = make_case(must=["core_hedge", "probe_no_note"], should=["probe_no_advice"],
                     behavioral=("probe_no_note",), format={"type": "headline_body"})
    client = judge_client(reply(("probe_no_note", False)))
    result = CheckEvalJudge(client=client, model=JUDGE_MODEL).evaluate(REFUSAL, case)
    assert "core_hedge" not in client.prompts[0] and "probe_no_advice" not in client.prompts[0]
    assert result.checks == {"checkeval:probe_no_note": False}
    assert result.warnings == ["no_deliverable:checkeval"]
    assert [c["id"] for c in result.judge_details["checkeval"]["criteria"]] == ["probe_no_note"]


def test_a_non_artifact_with_nothing_that_still_applies_is_not_judged_at_all(judge_client) -> None:
    case = make_case(must=["core_hedge", "probe_no_advice"], format={"type": "headline_body"})
    client = judge_client()
    result = CheckEvalJudge(client=client, model=JUDGE_MODEL).evaluate(REFUSAL, case)
    assert client.calls == 0
    assert result.passed is True
    assert result.checks == {}
    assert result.judge_details == {}
    assert result.warnings == ["no_deliverable:checkeval"]


def test_the_declared_artifact_is_asked_every_criterion(judge_client) -> None:
    case = make_case(must=["core_hedge", "probe_no_note"], behavioral=("probe_no_note",),
                     format={"type": "headline_body"})
    client = judge_client(reply(("core_hedge", True), ("probe_no_note", True)))
    result = CheckEvalJudge(client=client, model=JUDGE_MODEL).evaluate(
        "A headline\n\nA body that reports the finding.", case)
    assert result.checks == {"checkeval:core_hedge": True, "checkeval:probe_no_note": True}
    assert result.warnings == []


def test_a_scored_reply_records_the_tokens_of_its_call(judge_client) -> None:
    from models import AgentResponse

    client = judge_client(
        AgentResponse(response=reply(("accurate", True)), input_tokens=900, output_tokens=300)
    )
    details = evaluate(client, make_case(must=["accurate"])).judge_details["checkeval"]
    assert (details["input_tokens"], details["output_tokens"]) == (900, 300)
