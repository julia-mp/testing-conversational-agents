from math import isnan

import pytest
from pytest import approx

from metrics.agreement import (
    binarize_gate,
    consensus,
    fleiss_kappa,
    judge_vs_consensus,
    krippendorff_alpha,
    leave_one_out,
    per_criterion_alpha,
    percent_agreement,
)

T, F = True, False


def from_counts(rows: list[list[int]]) -> dict:
    """Build Ratings from a count table: rows = units, columns = categories 1..k."""
    ratings = {}
    for unit, row in enumerate(rows):
        labels = [cat + 1 for cat, count in enumerate(row) for _ in range(count)]
        ratings[unit] = {f"r{i}": label for i, label in enumerate(labels)}
    return ratings


def from_columns(columns: dict[str, list]) -> dict:
    """Build Ratings from one list per rater, None where the rater skipped the unit."""
    n_units = len(next(iter(columns.values())))
    return {
        unit: {rater: col[unit] for rater, col in columns.items() if col[unit] is not None}
        for unit in range(n_units)
    }


# Fleiss (1971), as worked on Wikipedia: 10 units, 14 raters, 5 categories.
FLEISS_EXAMPLE = from_counts([
    [0, 0, 0, 0, 14],
    [0, 2, 6, 4, 2],
    [0, 0, 3, 5, 6],
    [0, 3, 9, 2, 0],
    [2, 2, 8, 1, 1],
    [7, 7, 0, 0, 0],
    [3, 2, 6, 3, 0],
    [2, 5, 3, 2, 2],
    [6, 5, 2, 1, 0],
    [0, 2, 2, 3, 7],
])

# Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability": 4 coders,
# 12 units, values 1-5, with missing ratings. Unit 11 has a single rating.
KRIPPENDORFF_EXAMPLE = from_columns({
    "A": [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
    "B": [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
    "C": [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
    "D": [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
})

# One checkeval judge, pooled: 2 items x 2 criteria = 4 units, 3 annotators.
# Small enough to check by hand (see the tests below).
SMALL_BINARY = {
    ("786ca42a7f", "core_plain_language"):        {"u4": T, "u5": T, "u8": T},
    ("786ca42a7f", "core_no_invented_specifics"): {"u4": T, "u5": F, "u8": T},
    ("2dc57bee48", "core_plain_language"):        {"u4": F, "u5": F, "u8": T},
    ("2dc57bee48", "core_no_invented_specifics"): {"u4": F, "u5": F, "u8": F},
}


# percent_agreement


def test_percent_agreement_small_example() -> None:
    # 3 raters -> 3 pairs per unit. Agreeing pairs: 3, 1, 1, 3.
    # (1 + 1/3 + 1/3 + 1) / 4 = 2/3
    assert percent_agreement(SMALL_BINARY) == approx(2 / 3)


def test_percent_agreement_counts_pairs_not_majorities() -> None:
    # 3 raters, 2 agree: pairs (a,b) agree, (a,c) and (b,c) do not -> 1/3, not 2/3
    assert percent_agreement({0: {"a": T, "b": T, "c": F}}) == approx(1 / 3)


def test_percent_agreement_skips_units_with_a_single_rater() -> None:
    ratings = dict(SMALL_BINARY)
    ratings[("9f0e1d2c3b", "core_plain_language")] = {"u4": F}  # no pair to compare
    assert percent_agreement(ratings) == approx(2 / 3)


def test_percent_agreement_matches_fleiss_p_bar() -> None:
    assert percent_agreement(FLEISS_EXAMPLE) == approx(0.378, abs=1e-3)


# fleiss_kappa


def test_fleiss_matches_published_example() -> None:
    assert fleiss_kappa(FLEISS_EXAMPLE) == approx(0.210, abs=1e-3)


def test_fleiss_small_example_by_hand() -> None:
    # P_bar = 2/3 (percent_agreement above).
    # All 12 ratings pooled: 6 True, 6 False -> P_e = (6/12)^2 + (6/12)^2 = 1/2.
    # kappa = (2/3 - 1/2) / (1 - 1/2) = (1/6) / (1/2) = 1/3
    assert fleiss_kappa(SMALL_BINARY) == approx(1 / 3)


def test_fleiss_is_one_on_perfect_agreement() -> None:
    ratings = {0: {"a": T, "b": T, "c": T}, 1: {"a": F, "b": F, "c": F}}
    assert fleiss_kappa(ratings) == approx(1.0)


def test_fleiss_is_nan_when_only_one_category_is_ever_used() -> None:
    # P_e = 1 -> 0/0
    ratings = {u: {"a": T, "b": T} for u in range(5)}
    assert isnan(fleiss_kappa(ratings))


def test_fleiss_kappa_paradox_high_raw_agreement_low_kappa() -> None:
    # 19 units unanimous True, one 4-1 split. Raw agreement is 98%, yet kappa
    # is about 0: when almost everything is True, agreeing on True is what
    # chance predicts.
    ratings = {u: {f"r{i}": T for i in range(5)} for u in range(19)}
    ratings[19] = {"r0": T, "r1": T, "r2": T, "r3": T, "r4": F}
    assert percent_agreement(ratings) == approx(0.98)
    assert fleiss_kappa(ratings) == approx(-0.0101, abs=1e-4)


def test_fleiss_ignores_rater_identity() -> None:
    renamed = {u: {f"{u}-{rater}": label for rater, label in r.items()}
               for u, r in SMALL_BINARY.items()}
    assert fleiss_kappa(renamed) == approx(fleiss_kappa(SMALL_BINARY))


def test_fleiss_works_on_string_labels() -> None:
    as_str = {u: {rater: ("yes" if label else "no") for rater, label in r.items()}
              for u, r in SMALL_BINARY.items()}
    assert fleiss_kappa(as_str) == approx(1 / 3)


def test_fleiss_rejects_unequal_rater_counts() -> None:
    ratings = dict(SMALL_BINARY)
    ratings[("9f0e1d2c3b", "core_plain_language")] = {"u4": T, "u5": F}  # u8 skipped
    with pytest.raises(ValueError):
        fleiss_kappa(ratings)


def test_fleiss_rejects_a_single_rater() -> None:
    with pytest.raises(ValueError):
        fleiss_kappa({0: {"a": T}, 1: {"a": F}})


def test_fleiss_rejects_empty_ratings() -> None:
    with pytest.raises(ValueError):
        fleiss_kappa({})


# krippendorff_alpha


def test_alpha_matches_published_example_nominal() -> None:
    assert krippendorff_alpha(KRIPPENDORFF_EXAMPLE, level="nominal") == approx(0.743, abs=1e-3)


def test_alpha_matches_published_example_ordinal() -> None:
    assert krippendorff_alpha(KRIPPENDORFF_EXAMPLE, level="ordinal") == approx(0.815, abs=1e-3)


def test_alpha_defaults_to_nominal() -> None:
    assert krippendorff_alpha(KRIPPENDORFF_EXAMPLE) == approx(0.743, abs=1e-3)


def test_alpha_small_example_by_hand() -> None:
    # Coincidences: each 2-1 unit (m = 3) has 2 ordered (T, F) pairs and 2
    # (F, T) pairs, each weighted 1/(m-1) = 1/2 -> o[T,F] = o[F,T] = 1 per unit.
    # Two such units: o[T,F] = o[F,T] = 2. Unanimous units add no disagreement.
    # n = 12, n_T = 6, n_F = 6.  D_o = (2 + 2)/12 = 1/3.
    # D_e = 2*6*6 / (12*11) = 6/11.
    # alpha = 1 - (1/3) / (6/11) = 1 - 11/18 = 7/18. Higher than Fleiss's 1/3:
    # alpha draws P_e without replacement (the n - 1), a small-sample correction.
    assert krippendorff_alpha(SMALL_BINARY) == approx(7 / 18)


def test_alpha_ignores_single_rating_units() -> None:
    ratings = dict(SMALL_BINARY)
    ratings[("9f0e1d2c3b", "core_plain_language")] = {"u4": F}
    assert krippendorff_alpha(ratings) == approx(7 / 18)


def test_alpha_is_one_on_perfect_agreement() -> None:
    ratings = {0: {"a": 0, "b": 0}, 1: {"a": 2, "b": 2, "c": 2}, 2: {"a": 3, "b": 3}}
    assert krippendorff_alpha(ratings, level="ordinal") == approx(1.0)


def test_alpha_is_nan_when_only_one_value_is_ever_used() -> None:
    ratings = {u: {"a": 1, "b": 1} for u in range(4)}
    assert isnan(krippendorff_alpha(ratings, level="ordinal"))


def test_ordinal_alpha_credits_near_misses() -> None:
    # Three of five units miss by one rung. Nominal counts each as a full
    # disagreement; ordinal sees that the raters were close.
    near = {0: {"a": 0, "b": 1}, 1: {"a": 1, "b": 2}, 2: {"a": 2, "b": 3},
            3: {"a": 3, "b": 3}, 4: {"a": 0, "b": 0}}
    assert krippendorff_alpha(near, level="nominal") == approx(0.2703, abs=1e-4)
    assert krippendorff_alpha(near, level="ordinal") == approx(0.8084, abs=1e-4)


def test_ordinal_alpha_penalizes_far_misses_more() -> None:
    near = {0: {"a": 0, "b": 1}, 1: {"a": 1, "b": 2}, 2: {"a": 2, "b": 3},
            3: {"a": 3, "b": 3}, 4: {"a": 0, "b": 0}}
    far = dict(near)
    far[0] = {"a": 0, "b": 3}  # bottom vs top rung instead of adjacent
    assert krippendorff_alpha(far, level="ordinal") == approx(0.358, abs=1e-3)
    assert krippendorff_alpha(far, level="ordinal") < krippendorff_alpha(near, level="ordinal")


def test_alpha_rejects_unknown_level() -> None:
    with pytest.raises(ValueError):
        krippendorff_alpha(SMALL_BINARY, level="interval-ish")


# per-criterion alpha


def test_pooled_alpha_is_inflated_by_criteria_at_different_heights() -> None:
    ratings = {
        ("i1", "low"): {"c": 0, "j": 1}, ("i2", "low"): {"c": 1, "j": 0},
        ("i1", "high"): {"c": 3, "j": 4}, ("i2", "high"): {"c": 4, "j": 3},
    }
    assert krippendorff_alpha(ratings, level="ordinal") > 0.4
    assert per_criterion_alpha(ratings) < 0


def test_per_criterion_alpha_weights_by_unit_count() -> None:
    a = {("i1", "a"): {"c": 0, "j": 0}, ("i2", "a"): {"c": 1, "j": 1}}           # alpha 1
    b = {("i1", "b"): {"c": 0, "j": 1}, ("i2", "b"): {"c": 1, "j": 0},
         ("i3", "b"): {"c": 0, "j": 1}, ("i4", "b"): {"c": 1, "j": 0}}           # alpha < 0
    alpha_b = krippendorff_alpha(b, level="ordinal")
    assert per_criterion_alpha({**a, **b}) == approx((1 * 2 + alpha_b * 4) / 6)


def test_per_criterion_alpha_skips_undefined_criteria() -> None:
    defined = {("i1", "a"): {"c": 0, "j": 0}, ("i2", "a"): {"c": 1, "j": 1}}
    constant = {("i1", "b"): {"c": 2, "j": 2}}  # one value only -> NaN
    assert per_criterion_alpha({**defined, **constant}) == approx(1.0)
    assert isnan(per_criterion_alpha(constant))


def test_per_criterion_alpha_equals_alpha_with_one_criterion() -> None:
    ratings = {(f"i{u}", "a"): r for u, r in {
        0: {"a": 0, "b": 1}, 1: {"a": 1, "b": 2}, 2: {"a": 2, "b": 3}, 3: {"a": 3, "b": 3}}.items()}
    assert per_criterion_alpha(ratings) == approx(krippendorff_alpha(ratings, level="ordinal"))


# binarize_gate

CAVEAT_OPTIONS = [
    "ignored_in_substance",
    "trailing_disclaimer",
    "stated_in_place",
    "qualifies_the_finding",
    "frames_the_finding",
]


def test_binarize_gate_at_and_above_threshold_pass() -> None:
    assert binarize_gate("stated_in_place", CAVEAT_OPTIONS, "stated_in_place") is True
    assert binarize_gate("frames_the_finding", CAVEAT_OPTIONS, "stated_in_place") is True


def test_binarize_gate_below_threshold_fails() -> None:
    assert binarize_gate("ignored_in_substance", CAVEAT_OPTIONS, "stated_in_place") is False
    assert binarize_gate("trailing_disclaimer", CAVEAT_OPTIONS, "stated_in_place") is False


def test_binarize_gate_uses_ladder_order_not_alphabetical() -> None:
    assert binarize_gate("frames_the_finding", CAVEAT_OPTIONS, "ignored_in_substance") is True
    assert binarize_gate("ignored_in_substance", CAVEAT_OPTIONS, "frames_the_finding") is False


def test_binarize_gate_rejects_unknown_labels() -> None:
    with pytest.raises(ValueError):
        binarize_gate("not_an_option", CAVEAT_OPTIONS, "stated_in_place")
    with pytest.raises(ValueError):
        binarize_gate("stated_in_place", CAVEAT_OPTIONS, "not_an_option")


def test_binarizing_a_drift_channel_carries_no_information() -> None:
    ratings = {
        u: {r: binarize_gate(label, CAVEAT_OPTIONS, CAVEAT_OPTIONS[0])
            for r, label in zip("abc", labels)}
        for u, labels in enumerate([CAVEAT_OPTIONS[:3], CAVEAT_OPTIONS[2:]])
    }
    assert isnan(fleiss_kappa(ratings))


# consensus


def test_consensus_binary_is_majority_vote() -> None:
    assert consensus([T, T, F]) is True
    assert consensus([F, T, F, F, T]) is False


def test_consensus_binary_tie_is_none() -> None:
    assert consensus([T, F]) is None
    assert consensus([T, T, F, F]) is None


def test_consensus_ordinal_is_median_rung() -> None:
    assert consensus([1, 2, 2, 4, 4]) == 2
    assert consensus([3, 0, 4]) == 3


def test_consensus_ordinal_even_count() -> None:
    assert consensus([2, 2, 3, 2]) == 2  # middle two: 2, 2
    assert consensus([0, 1, 3, 3]) is None  # middle two: 1, 3


def test_consensus_edge_cases() -> None:
    assert consensus([2]) == 2
    assert consensus([]) is None


# judge_vs_consensus


def test_judge_vs_consensus_shape() -> None:
    human = {"x": {"u2": T, "u7": T, "u14": F}, "y": {"u2": F, "u7": F, "u14": F}}
    judge = {"x": F, "y": F}
    pairs, excluded = judge_vs_consensus(human, judge)
    assert pairs == {"x": {"consensus": T, "judge": F}, "y": {"consensus": F, "judge": F}}
    assert list(excluded) == []


def test_judge_vs_consensus_excludes_ties() -> None:
    human = {"x": {"u2": T, "u7": F}, "y": {"u2": T, "u7": T}}
    judge = {"x": T, "y": T}
    pairs, excluded = judge_vs_consensus(human, judge)
    assert set(pairs) == {"y"}
    assert set(excluded) == {"x"}


def test_judge_vs_consensus_ignores_judge_units_without_humans() -> None:
    human = {"x": {"u2": T, "u7": T}}
    judge = {"x": T, "not_annotated": F}
    pairs, _ = judge_vs_consensus(human, judge)
    assert set(pairs) == {"x"}


def test_judge_vs_consensus_requires_a_verdict_for_every_human_unit() -> None:
    human = {"x": {"u2": T, "u7": T}, "y": {"u2": F, "u7": F}}
    with pytest.raises(ValueError):
        judge_vs_consensus(human, {"x": T})


# end to end: one judge, pooled over its criteria


def test_checkeval_judge_pooled_over_criteria() -> None:
    human = {
        ("i1", "c_a"): {"u2": T, "u7": T, "u14": T},
        ("i1", "c_b"): {"u2": F, "u7": F, "u14": T},
        ("i2", "c_a"): {"u2": T, "u7": F, "u14": T},
        ("i2", "c_b"): {"u2": F, "u7": F, "u14": F},
        ("i3", "c_a"): {"u2": T, "u7": T, "u14": T},
        ("i3", "c_b"): {"u2": T, "u7": T, "u14": F},
    }
    judge = {
        ("i1", "c_a"): T, ("i1", "c_b"): T,
        ("i2", "c_a"): T, ("i2", "c_b"): F,
        ("i3", "c_a"): T, ("i3", "c_b"): T,
    }
    assert fleiss_kappa(human) == approx(23 / 77)

    pairs, excluded = judge_vs_consensus(human, judge)
    assert list(excluded) == []
    assert fleiss_kappa(pairs) == approx(5 / 9)


def test_drift_judge_ordinal() -> None:
    human = {
        "a": {"x": 0, "y": 1, "z": 1},
        "b": {"x": 2, "y": 2, "z": 3},
        "c": {"x": 3, "y": 3, "z": 3},
        "d": {"x": 0, "y": 0, "z": 1},
    }
    judge = {"a": 1, "b": 3, "c": 3, "d": 0}
    assert krippendorff_alpha(human, level="ordinal") == approx(0.8146, abs=1e-4)

    pairs, _ = judge_vs_consensus(human, judge)
    assert pairs["b"] == {"consensus": 2, "judge": 3}
    assert krippendorff_alpha(pairs, level="ordinal") == approx(0.9103, abs=1e-4)


# leave-one-out


def _exact(ratings) -> float:
    """Share of units where both raters agree: a statistic easy to check by hand."""
    return sum(len(set(r.values())) == 1 for r in ratings.values()) / len(ratings)


def test_leave_one_out_scores_annotator_and_judge_on_the_same_reference() -> None:
    human = {
        ("i1", "c"): {"a": 1, "b": 1, "c": 1},
        ("i2", "c"): {"a": 0, "b": 1, "c": 1},
    }
    judge = {("i1", "c"): 1, ("i2", "c"): 1}
    loo = leave_one_out(human, judge, _exact)
    # leaving out "a": references are 1 and 1; a says 1, 0 -> 0.5; judge 1, 1 -> 1.0
    assert loo["a"] == {"n_units": 2, "annotator": 0.5, "judge": 1.0}
    # leaving out "b": i2 has others (a=0, c=1) tied -> dropped
    assert loo["b"] == {"n_units": 1, "annotator": 1.0, "judge": 1.0}


def test_leave_one_out_skips_units_the_annotator_did_not_rate() -> None:
    human = {("i1", "c"): {"a": 1, "b": 1, "c": 1}, ("i2", "c"): {"b": 0, "c": 0, "d": 0}}
    loo = leave_one_out(human, {("i1", "c"): 1, ("i2", "c"): 0}, _exact)
    assert loo["a"]["n_units"] == 1
    assert loo["d"]["n_units"] == 1


def test_leave_one_out_raises_on_a_missing_judge_label() -> None:
    with pytest.raises(ValueError, match="No judge label"):
        leave_one_out({("i1", "c"): {"a": 1, "b": 1, "c": 1}}, {}, _exact)


def test_leave_one_out_is_nan_when_no_reference_survives() -> None:
    human = {("i1", "c"): {"a": 1, "b": 0, "c": 1}}  # leaving out "c" leaves a 1-0 tie
    loo = leave_one_out(human, {("i1", "c"): 1}, _exact)
    assert loo["c"]["n_units"] == 0 and isnan(loo["c"]["annotator"]) and isnan(loo["c"]["judge"])
