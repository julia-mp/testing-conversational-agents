"""Shared numeric primitives for every metrics consumer.

The bottom layer of the metrics package: the pass@k estimator, the pooled rates,
and the two mean/spread helpers that tolerate missing values.

Two conventions hold throughout:

* NaN means "not measurable here", never zero. A cell with fewer runs than k
  carries no information about pass@k, so it is dropped from an aggregate rather
  than scored.
* Pooled rates and per-cell rates are kept distinct. `calculate_pass_rate` pools
  runs; `calculate_pass_at_k(records, 1)` averages per-cell rates. They coincide
  only when every cell has the same number of runs.
"""

import statistics
from collections import defaultdict
from math import comb, isnan, nan

K_VALUES = (1, 3, 5)


# spread helpers


def nanmean(values) -> float:
    """Mean over the measurable values, or NaN when none are."""
    kept = [v for v in values if v is not None and not (isinstance(v, float) and isnan(v))]
    return sum(kept) / len(kept) if kept else nan


def sd(values: list[float]) -> float:
    """Sample standard deviation; undefined for a single observation."""
    return statistics.stdev(values) if len(values) > 1 else nan


# pass@k


def pass_at_k_estimate(n: int, c: int, k: int) -> float:
    """Chen et al. 2021 unbiased estimator: 1 - C(n-c, k) / C(n, k).

    Undefined for k > n, where C(n, k) = 0: a cell with fewer runs than k
    carries no information about pass@k. Returns NaN there so the cell is
    dropped from the aggregate rather than scored.

    Within the defined region the guard is unnecessary: comb(n-c, k) is already
    0 when n-c < k, so the formula yields 1.0 on its own.
    """
    if k > n:
        return nan
    return 1.0 - comb(n - c, k) / comb(n, k)


def _cell_key(result) -> tuple:
    return (result["case_id"], result.get("version") or (result["model"], result["prompt"]))


def _cell_pass_estimates(results, k: int) -> list[float]:
    """Per-cell pass@k estimates, one per (case, configuration) cell.

    NaN entries mark cells with fewer than k runs. Kept in the list so callers
    can distinguish "no cell supports k" from "no cells at all".
    """
    grouped = defaultdict(list)
    for result in results:
        grouped[_cell_key(result)].append(result["passed"])
    return [
        pass_at_k_estimate(len(runs), sum(runs), k)
        for runs in grouped.values()
    ]


def pass_at_k_support(results, k: int) -> tuple[int, int]:
    """(cells that can support pass@k, total cells).

    Partial coverage means some cell has fewer than k runs - normally because
    errored generations were dropped before evaluation. That is an integrity
    problem, not a result, so it is surfaced alongside the metric rather than
    averaged away.
    """
    estimates = _cell_pass_estimates(results, k)
    return sum(1 for est in estimates if not isnan(est)), len(estimates)


def calculate_pass_at_k(results, k: int) -> float:
    """Mean per-cell pass@k over the cells that can support k.

    Cells with fewer than k runs contribute nothing - they are excluded from the
    mean, never counted as passes. Returns NaN when no cell supports k, so an
    unsupported metric reads as absent instead of as a perfect score. Report it
    with `pass_at_k_support` so a partial denominator is visible.
    """
    estimates = [est for est in _cell_pass_estimates(results, k) if not isnan(est)]
    if not estimates:
        return nan
    return sum(estimates) / len(estimates)


# pooled rates


def calculate_pass_rate(results) -> float:
    """Passes over runs, pooled across whatever scope `results` covers.

    Pooling is what distinguishes this from pass@1: an unequal grid weights the
    cells with more runs more heavily. See the module docstring.
    """
    total = len(results)
    if total == 0:
        return 0.0
    return sum(r["passed"] for r in results) / total


def calculate_warn_rate(results) -> float:
    """Fraction of runs that passed but drifted."""
    total = len(results)
    if total == 0:
        return 0.0
    return sum(1 for r in results if r.get("status") == "warn") / total
