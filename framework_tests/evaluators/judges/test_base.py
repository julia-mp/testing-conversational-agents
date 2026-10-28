"""Plumbing every judge style shares: the gate, the call, and the envelope."""

from evaluators.judges.base import LLMJudgeBase
from models import AgentResponse, Case, EvaluatorResult

JUDGE_MODEL = "judge/fake-1"


class _StubJudge(LLMJudgeBase):
    """Minimal concrete judge: hands the parsed call straight back to the test."""

    style = "checkeval"

    def evaluate(self, response, test_case, tool_calls=None) -> EvaluatorResult:
        call = self._call_judge("system", "user")
        if not call.ok:
            return self._error_result(call)
        return EvaluatorResult(
            passed=True, checks={}, judge_details={self.style: self._details(**call.parsed)}
        )


def make_case(**kwargs) -> Case:
    return Case(
        id="pr-1",
        category="overclaim",
        difficulty="easy",
        description="judge plumbing",
        input="Review the draft.",
        **kwargs,
    )


def judge(client) -> _StubJudge:
    return _StubJudge(client=client, model=JUDGE_MODEL)


def test_should_run_only_when_the_case_carries_this_style() -> None:
    stub = judge(None)
    assert stub.should_run(make_case()) is False
    assert stub.should_run(
        make_case(llm_judges={"mcq": {"questions": [{
            "id": "q1", "text": "t",
            "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
            "min_acceptable": "a",
        }]}})
    ) is False
    assert stub.should_run(
        make_case(llm_judges={"checkeval": {"must": [{"id": "c1", "text": "t"}]}})
    ) is True


def test_plain_json_is_parsed(judge_client) -> None:
    result = judge(judge_client('{"verdict": "ok"}')).evaluate("r", make_case())
    assert result.judge_details["checkeval"]["verdict"] == "ok"


def test_fenced_json_is_parsed(judge_client) -> None:
    client = judge_client('Here you go:\n```json\n{"verdict": "ok"}\n```\n')
    result = judge(client).evaluate("r", make_case())
    assert result.judge_details["checkeval"]["verdict"] == "ok"


def test_details_are_stamped_with_judge_model(judge_client) -> None:
    result = judge(judge_client('{"verdict": "ok"}')).evaluate("r", make_case())
    details = result.judge_details["checkeval"]
    assert details["judge_model"] == JUDGE_MODEL


def test_unparseable_reply_leaves_the_run_unscored(judge_client) -> None:
    result = judge(judge_client("not json at all")).evaluate("r", make_case())
    assert result.checks == {}
    assert "JSON parse failed" in result.error
    details = result.judge_details["checkeval"]
    assert "JSON parse failed" in details["error"]
    # the raw text survives for calibration and debugging
    assert details["raw"] == "not json at all"


def test_a_reply_cut_at_max_tokens_is_reported_as_truncated(judge_client) -> None:
    cut = AgentResponse(
        response='```json\n{"criteria": [{"id": "c1", "reason": "The brief stri',
        finish_reason="length",
        output_tokens=3000,
    )
    result = judge(judge_client(cut)).evaluate("r", make_case())
    assert result.checks == {}
    assert "truncated at max_tokens" in result.error
    details = result.judge_details["checkeval"]
    assert details["finish_reason"] == "length"
    assert details["output_tokens"] == 3000


def test_a_malformed_reply_that_finished_normally_stays_a_parse_failure(judge_client) -> None:
    done = AgentResponse(response="not json at all", finish_reason="stop", output_tokens=12)
    result = judge(judge_client(done)).evaluate("r", make_case())
    assert "JSON parse failed" in result.error
    assert result.judge_details["checkeval"]["finish_reason"] == "stop"


def test_json_array_is_rejected_as_not_an_object(judge_client) -> None:
    result = judge(judge_client("[1, 2]")).evaluate("r", make_case())
    assert result.error == "judge JSON was not an object"
    assert result.judge_details["checkeval"]["error"] == "judge JSON was not an object"


def test_provider_error_leaves_the_run_unscored(judge_client) -> None:
    result = judge(judge_client(None)).evaluate("r", make_case())
    assert result.checks == {}
    assert result.error == "provider exploded"
    assert result.judge_details["checkeval"]["error"] == "provider exploded"


def test_transport_exception_does_not_escape(judge_client) -> None:
    result = judge(judge_client(TimeoutError("read timed out"))).evaluate("r", make_case())
    assert result.error == "TimeoutError: read timed out"
    assert result.judge_details["checkeval"]["error"] == "TimeoutError: read timed out"



def test_conversation_is_formatted_with_the_input_as_the_last_turn() -> None:
    case = make_case(conversation=[
        {"role": "user", "content": "First ask."},
        {"role": "assistant", "content": "First reply."},
    ])
    assert LLMJudgeBase._format_conversation(case) == (
        "User: First ask.\n"
        "Assistant: First reply.\n"
        "User: Review the draft."
    )


def test_conversation_of_a_single_turn_case_is_just_the_input() -> None:
    assert LLMJudgeBase._format_conversation(make_case()) == "User: Review the draft."


def test_the_provider_default_thinking_is_stamped_as_none(judge_client) -> None:
    client = judge_client('{"verdict": "ok"}')
    result = judge(client).evaluate("r", make_case())
    assert result.judge_details["checkeval"]["reasoning_effort"] is None
    assert client.kwargs[0]["reasoning_effort"] is None


def test_a_set_thinking_level_is_sent_and_stamped(judge_client) -> None:
    client = judge_client('{"verdict": "ok"}')
    stub = _StubJudge(client=client, model=JUDGE_MODEL, reasoning_effort="low")
    result = stub.evaluate("r", make_case())
    assert result.judge_details["checkeval"]["reasoning_effort"] == "low"
    assert client.kwargs[0]["reasoning_effort"] == "low"


def test_the_judge_never_sends_a_temperature(judge_client) -> None:
    client = judge_client('{"verdict": "ok"}')
    judge(client).evaluate("r", make_case())
    assert "temperature" not in client.kwargs[0]
