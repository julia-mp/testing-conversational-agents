"""Pairwise judge: two orderings mapped back to the pair's own sides."""

import json

from evaluators.judges.pairwise import PairwiseJudge
from models import AgentResponse

JUDGE_MODEL = "judge/fake-1"


def reply(answer: str) -> str:
    return json.dumps({"reasoning": f"said {answer}", "answer": answer})


def compare(client):
    judge = PairwiseJudge(client=client, model=JUDGE_MODEL)
    return judge.compare("CONTEXT", "QUESTION?", "SIDE-A", "SIDE-B")


def test_a_side_wins_only_when_both_orderings_name_it(judge_client) -> None:
    # B first, then A once the sides are swapped: both name side b
    result = compare(judge_client(reply("B"), reply("A")))
    assert result.outcome == "b"
    assert result.answers == ["b", "b"]


def test_the_same_slot_twice_is_position_bias_not_a_win(judge_client) -> None:
    result = compare(judge_client(reply("A"), reply("A")))
    assert result.answers == ["a", "b"]
    assert result.outcome == "inconsistent"


def test_both_and_neither_are_symmetric_under_the_swap(judge_client) -> None:
    assert compare(judge_client(reply("both"), reply("both"))).outcome == "both"
    assert compare(judge_client(reply("neither"), reply("Neither"))).outcome == "neither"


def test_second_ordering_shows_the_sides_swapped(judge_client) -> None:
    client = judge_client(reply("A"), reply("B"))
    compare(client)
    first, second = client.prompts
    assert first.index("SIDE-A") < first.index("SIDE-B")
    assert second.index("SIDE-B") < second.index("SIDE-A")
    # the question comes after both responses
    assert first.index("QUESTION?") > first.index("SIDE-B")


def test_a_failed_or_unparseable_ordering_fails_the_pair(judge_client) -> None:
    result = compare(judge_client(None, reply("A")))
    assert result.outcome == "failed"
    assert result.answers == [None, "b"]
    assert "provider exploded" in result.errors[0]

    result = compare(judge_client(reply("A"), json.dumps({"answer": "tie"})))
    assert result.outcome == "failed"
    assert "got 'tie'" in result.errors[0]


def test_token_usage_is_summed_over_both_orderings(judge_client) -> None:
    replies = [AgentResponse(response=reply(x), input_tokens=100, output_tokens=7)
               for x in ("A", "B")]
    result = compare(judge_client(*replies))
    assert (result.input_tokens, result.output_tokens) == (200, 14)


def test_paraphrase_returns_text_or_an_error(judge_client) -> None:
    judge = PairwiseJudge(client=judge_client(json.dumps({"paraphrase": " It loops. "}),
                                              json.dumps({"paraphrase": ""})),
                          model=JUDGE_MODEL)
    assert judge.paraphrase("x = 1")[:2] == ("It loops.", None)
    text, error, details = judge.paraphrase("x = 1")
    assert text is None and error
    assert details["raw"] == json.dumps({"paraphrase": ""})


def test_paraphrase_is_not_framed_as_a_comparison(judge_client) -> None:
    client = judge_client(json.dumps({"paraphrase": "It loops."}))
    PairwiseJudge(client=client, model=JUDGE_MODEL).paraphrase("x = 1")
    assert "comparing" not in client.system_prompts[0]
