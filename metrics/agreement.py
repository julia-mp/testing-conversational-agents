"""Agreement statistics for judge calibration: human-human and judge-human.

Every function takes ratings in one shape, `{unit: {rater_id: label}}`. A unit is
one output answered on one criterion, `(item_id, criterion)`, and a judge is
calibrated as a unit by putting the units of all its criteria in the same dict.
A rater is an annotator id ("u4"), or "consensus" / "judge" for judge-human.
A label is a bool for checkeval answers and a rung index for MCQs.

Checkeval judges use `fleiss_kappa` and mcq judges use ordinal
`krippendorff_alpha`, computed per criterion and averaged (`per_criterion_alpha`).
Alpha rather than weighted kappa because weighted kappa is
defined for two raters, while alpha takes any number of raters and missing
ratings. `binarize_gate` is not part of calibration, only a diagnostic of
agreement on the pass/fail cut itself.

Two conventions hold throughout:

* NaN means undefined (chance agreement is total: only one category was ever
  used), never 1.0. Agreement on a criterion nobody failed says nothing about
  whether raters can tell pass from fail.
* `percent_agreement` is reported next to kappa. On a skewed criterion raw
  agreement can be 98% with kappa near 0 (the kappa paradox).
"""

from collections import Counter
from collections.abc import Callable, Hashable
from itertools import permutations
from math import isnan
from typing import Literal

Label = Hashable
Ratings = dict[Hashable, dict[str, Label]]


def percent_agreement(ratings: Ratings) -> float:
    """Mean over units of the share of rater pairs that agree (Fleiss's P-bar).

    Counts pairs, not majorities: 3 raters with labels (T, T, F) agree on 1 of
    3 pairs. Units with fewer than two raters have no pair and are skipped.
    """
    p_i = []

    for unit_ratings in ratings.values():
        n = len(unit_ratings)
        if n < 2:
            continue
        counts = Counter(unit_ratings.values())
        agreeing_pairs = sum(c * (c - 1) for c in counts.values())
        p_i.append(agreeing_pairs / (n * (n - 1)))

    p_bar = sum(p_i) / len(p_i) if p_i else float('nan')

    return p_bar


def fleiss_kappa(ratings: Ratings) -> float:
    """Fleiss' kappa: (P_bar - P_e) / (1 - P_e), with P_bar from `percent_agreement`.

    P_e is the sum over categories of p_j^2, p_j being the share of all ratings
    in category j. Rater identity is ignored, so different annotators on
    different units is fine, but the count must not vary. Unequal counts raise.
    """
    if not ratings:
        raise ValueError("Empty ratings")

    n_raters = None
    for unit_ratings in ratings.values():
        if n_raters is None:
            n_raters = len(unit_ratings)
            if n_raters < 2:
                raise ValueError("Fewer than two raters per unit")
        elif len(unit_ratings) != n_raters:
            raise ValueError("Unequal rater counts")

    p_bar = percent_agreement(ratings)

    all_labels = [label for unit_ratings in ratings.values() for label in unit_ratings.values()]
    counts = Counter(all_labels)
    total = sum(counts.values())
    p_e = sum((count / total) ** 2 for count in counts.values())

    if p_e == 1:
        return float('nan')

    return (p_bar - p_e) / (1 - p_e)


def krippendorff_alpha(ratings: Ratings, level: Literal["nominal", "ordinal"] = "nominal") -> float:
    """Krippendorff's alpha, 1 - D_o / D_e, at the "nominal" or "ordinal" level.

    Built from the coincidence matrix: each unit with m >= 2 ratings adds every
    ordered pair of its values (c, k) with weight 1 / (m - 1); single-rating
    units are unpairable and drop out. With n_c the row totals and n their sum,

        D_o = sum o_ck * d2(c, k) / n
        D_e = sum n_c * n_k * d2(c, k) / (n * (n - 1))

    Nominal: d2 = 0 if c == k else 1.
    Ordinal: d2 = (sum of n_g for g from c to k - (n_c + n_k) / 2) ** 2, so the
    distance between two rungs depends on how many ratings lie between them.

    Returns NaN when D_e == 0, which includes ratings with no pairable unit.
    """
    if level not in ("nominal", "ordinal"):
        raise ValueError(f"Unknown level {level!r}")

    pairable = [list(r.values()) for r in ratings.values() if len(r) >= 2]
    totals = Counter(label for labels in pairable for label in labels)
    n = sum(totals.values())

    def d2(c: Label, k: Label) -> float:
        if level == "nominal":
            return 0 if c == k else 1
        low, high = min(c, k), max(c, k)
        between = sum(n_g for g, n_g in totals.items() if low <= g <= high)
        return (between - (totals[c] + totals[k]) / 2) ** 2

    d_e = sum(n_c * n_k * d2(c, k) for c, n_c in totals.items() for k, n_k in totals.items())
    if d_e == 0:
        return float('nan')
    d_e /= n * (n - 1)

    d_o = sum(
        d2(c, k) / (len(labels) - 1)
        for labels in pairable
        for c, k in permutations(labels, 2)
    ) / n

    return 1 - d_o / d_e


def by_criterion(ratings: Ratings) -> dict[Hashable, Ratings]:
    """Split ratings keyed by `(item_id, criterion)` units into one dict per criterion."""
    split: dict[Hashable, Ratings] = {}
    for unit, unit_ratings in ratings.items():
        split.setdefault(unit[1], {})[unit] = unit_ratings
    return split


def per_criterion_alpha(ratings: Ratings, level: Literal["nominal", "ordinal"] = "ordinal") -> float:
    """Alpha computed within each criterion, averaged weighted by its unit count.

    The mcq judge statistic. Alpha over all of a judge's units at once is
    inflated when its criteria sit at different heights of their ladders.
    Criteria where alpha is undefined (NaN: a single value used, or no pairable
    unit) are left out of the mean; NaN when no criterion is defined.
    """
    total = weight = 0.0
    for sub in by_criterion(ratings).values():
        alpha = krippendorff_alpha(sub, level=level)
        if not isnan(alpha):
            total += alpha * len(sub)
            weight += len(sub)
    return total / weight if weight else float("nan")


def binarize_gate(label: str, options: list[str], min_acceptable: str) -> bool:
    """True when `label` sits at or above `min_acceptable` on the ladder."""
    return options.index(label) >= options.index(min_acceptable)


def consensus(labels: list[Label]) -> Label | None:
    """The median label, or None when there is no consensus.

    With an even count the two middle labels must be equal. For bools this is
    majority vote and for rung ints the median rung, so labels must be ordered
    values, never option-id strings.
    """
    if not labels:
        return None

    ordered = sorted(labels)
    middle = len(ordered) // 2

    if len(ordered) % 2 == 0 and ordered[middle - 1] != ordered[middle]:
        return None

    return ordered[middle]


def judge_vs_consensus(
    human: Ratings, judge: dict[Hashable, Label]
) -> tuple[Ratings, list[Hashable]]:
    """Pair each unit's human consensus with the judge's label.

    Returns `({unit: {"consensus": c, "judge": j}}, excluded_units)`. The pairs
    are Ratings with two raters per unit, so `fleiss_kappa` and
    `krippendorff_alpha` apply unchanged. Units with no consensus are excluded
    and listed, not silently dropped; judge units no human rated are ignored.

    A human-rated unit with no judge label raises: a missing verdict is a
    pipeline bug, and silently shrinking the sample would hide it.
    """
    pairs = {}
    excluded = []

    for unit, unit_ratings in human.items():
        if unit not in judge:
            raise ValueError(f"No judge label for unit {unit!r}")

        # `is None`, not truthiness: False and rung 0 are valid consensus labels
        label = consensus(list(unit_ratings.values()))
        if label is None:
            excluded.append(unit)
        else:
            pairs[unit] = {"consensus": label, "judge": judge[unit]}

    return pairs, excluded


def leave_one_out(
    human: Ratings, judge: dict[Hashable, Label], statistic: Callable[[Ratings], float]
) -> dict[str, dict]:
    """Each annotator and the judge, scored against the consensus of the other annotators.

    Judge vs the 5-annotator consensus cannot be set beside human-human
    agreement: the consensus has already averaged out individual noise, so any
    sensible rater scores higher against it than raters score against each
    other. Here both sides face the same reference. For each annotator `a`, the
    consensus of everyone but `a` is the reference, and `statistic` scores `a`
    and the judge against it on the same units (those `a` rated and whose
    remaining annotators reach a consensus; an even count can tie). A judge as
    good as an annotator scores like one.

    Returns `{annotator: {"n_units", "annotator", "judge"}}`. Missing judge
    labels raise, as in `judge_vs_consensus`.
    """
    raters = sorted({rater for unit_ratings in human.values() for rater in unit_ratings})
    results = {}
    for left_out in raters:
        own, judged = {}, {}
        for unit, unit_ratings in human.items():
            if left_out not in unit_ratings:
                continue
            if unit not in judge:
                raise ValueError(f"No judge label for unit {unit!r}")
            reference = consensus([label for rater, label in unit_ratings.items() if rater != left_out])
            if reference is None:
                continue
            own[unit] = {"consensus": reference, "rater": unit_ratings[left_out]}
            judged[unit] = {"consensus": reference, "rater": judge[unit]}
        nan = float("nan")
        results[left_out] = {
            "n_units": len(own),
            "annotator": statistic(own) if own else nan,
            "judge": statistic(judged) if judged else nan,
        }
    return results
