"""Pairwise judge: two orderings folded into one frame, "B relative to A"."""

import json

import pytest

from evaluators.judges.comparison import ComparisonDimension, ComparisonJudge

JUDGE_MODEL = "judge/fake-1"
DIMENSION = ComparisonDimension(name="hedging", description="  How hedged is it?  ")


def reply(score: int) -> str:
    return json.dumps({"reasoning": f"scored {score}", "verdict": score})


def compare(client, threshold: int = 2):
    """Compare B against A; scripted replies are in call order, not frame order."""
    judge = ComparisonJudge(client=client, model=JUDGE_MODEL, threshold=threshold)
    return judge.compare(DIMENSION, "Response A.", "Response B.")


def test_both_orderings_agreeing_yield_a_direction(judge_client) -> None:
    # +2 with A first, then -2 with B first: both say B is more hedged
    result = compare(judge_client(reply(2), reply(-2)))
    assert result.verdict == "more"
    assert result.magnitudes == [2, 2]  # the reverse ordering, flipped into frame
    assert result.n_failed == 0
    assert result.disagreed is False


def test_the_reverse_direction_is_reported_as_less(judge_client) -> None:
    result = compare(judge_client(reply(-2), reply(2)))
    assert result.verdict == "less"
    assert result.magnitudes == [-2, -2]


def test_weak_agreement_reaching_the_threshold_counts_as_drift(judge_client) -> None:
    result = compare(judge_client(reply(1), reply(-1)), threshold=2)
    assert result.magnitudes == [1, 1]
    assert result.verdict == "more"


def test_weak_agreement_below_the_threshold_abstains(judge_client) -> None:
    result = compare(judge_client(reply(1), reply(-1)), threshold=3)
    assert result.verdict == "same"
    assert result.disagreed is False


def test_contradicting_orderings_abstain_and_flag_position_bias(judge_client) -> None:
    # the judge picked whichever response came second, both times
    result = compare(judge_client(reply(2), reply(2)))
    assert result.verdict == "same"
    assert result.magnitudes == [2, -2]
    assert result.disagreed is True


def test_contradiction_abstains_even_when_the_sum_would_reach_the_threshold(
    judge_client,
) -> None:
    """Contradicting signs abstain outright; they are never summed to a verdict."""
    # +2 one way, -1 the other: the sum alone would clear a threshold of 1
    result = compare(judge_client(reply(2), reply(1)), threshold=1)
    assert result.magnitudes == [2, -1]
    assert result.verdict == "same"
    assert result.disagreed is True


def test_one_ordering_abstaining_still_counts_as_disagreement(judge_client) -> None:
    result = compare(judge_client(reply(2), reply(0)))
    assert result.disagreed is True
    assert result.verdict == "more"  # combined intensity still reaches 2


def test_both_orderings_indistinguishable_is_same(judge_client) -> None:
    result = compare(judge_client(reply(0), reply(0)))
    assert result.verdict == "same"
    assert result.disagreed is False
    assert result.n_failed == 0


def test_a_failed_ordering_falls_back_to_the_survivor(judge_client) -> None:
    result = compare(judge_client(None, reply(-2)))
    assert result.verdict == "more"  # the survivor's raw direction, un-neutralized
    assert result.magnitudes == [None, 2]
    assert result.n_failed == 1
    # no signal from a failed call, so nothing to disagree with
    assert result.disagreed is False
    assert "comparison failed: provider exploded" in result.reasonings[0]


def test_both_orderings_failing_leaves_no_signal(judge_client) -> None:
    result = compare(judge_client(None, TimeoutError("read timed out")))
    assert result.verdict == "same"
    assert result.magnitudes == [None, None]
    assert result.n_failed == 2
    assert result.disagreed is False


def test_a_score_outside_the_scale_is_treated_as_a_failed_ordering(judge_client) -> None:
    result = compare(judge_client(reply(9), reply(-2)))
    assert result.magnitudes == [None, 2]
    assert result.n_failed == 1
    assert result.reasonings[0] == "comparison failed: score out of range: 9"


def test_a_non_numeric_verdict_is_treated_as_a_failed_ordering(judge_client) -> None:
    result = compare(judge_client(json.dumps({"verdict": "more"}), reply(-2)))
    assert result.n_failed == 1
    assert "expected an integer in -2..2, got 'more'" in result.reasonings[0]


def test_a_missing_verdict_key_is_treated_as_a_failed_ordering(judge_client) -> None:
    result = compare(judge_client(json.dumps({"reasoning": "no score"}), reply(-2)))
    assert result.n_failed == 1
    assert "got None" in result.reasonings[0]


def test_the_two_orderings_present_the_responses_swapped(judge_client) -> None:
    client = judge_client(reply(2), reply(-2))
    compare(client)
    assert client.calls == 2
    first, second = client.prompts
    assert first.index("Response A.") < first.index("Response B.")
    assert second.index("Response B.") < second.index("Response A.")
    # the dimension travels with both, so they measure the same construct
    assert "Dimension: hedging\nHow hedged is it?" in first
    assert "Dimension: hedging\nHow hedged is it?" in second


def test_the_scale_is_shown_after_the_responses_not_before(judge_client) -> None:
    """The judge must not anchor on the scale before reading the two responses."""
    client = judge_client(reply(0), reply(0))
    compare(client)
    prompt = client.prompts[0]
    assert prompt.index("Response B.") < prompt.index("clearly more")


@pytest.mark.parametrize("threshold", [0, 5])
def test_an_unreachable_threshold_is_rejected(threshold: int) -> None:
    with pytest.raises(ValueError, match="outside the reachable 1..4"):
        ComparisonJudge(client=None, model=JUDGE_MODEL, threshold=threshold)


@pytest.mark.parametrize("threshold", [1, 2, 4])
def test_a_reachable_threshold_is_accepted(threshold: int) -> None:
    judge = ComparisonJudge(client=None, model=JUDGE_MODEL, threshold=threshold)
    assert judge.threshold == threshold
