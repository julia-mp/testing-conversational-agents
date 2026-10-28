"""Shared numeric primitives for every metrics consumer.

The bottom layer of the metrics package: the two k-estimators, the pooled rates,
and the two mean/spread helpers that tolerate missing values.

pass@k and pass^k ask opposite questions of the same repeated runs, and the
study needs both. pass@k is the chance that AT LEAST ONE of k attempts passes 
and pass^k is the chance that ALL k pass.

Three conventions hold throughout:

* NaN means "not measurable here", never zero. A cell with fewer runs than k
  carries no information about pass@k, so it is dropped from an aggregate rather
  than scored.
* Pooled rates and per-cell rates are kept distinct. `calculate_pass_rate` pools
  runs; `calculate_pass_at_k(records, 1)` averages per-cell rates. They coincide
  only when every cell has the same number of scored runs.
* Unscored runs (see `models.results.Status`) leave both sides of every pass
  metric here. The cost of that lands on the pass rate: it becomes conditional
  on the agent having answered, and a configuration that answers 70% of the
  time is scored only on the 70% it survived.
"""

import statistics
from collections import defaultdict
from math import comb, isnan, nan

K_VALUES = (1, 2, 3, 5)


# scored vs unscored runs


UNSCORED_STATUSES = frozenset({"no_response", "error"})


def is_scored(result) -> bool:
    """True when the run carries a verdict about the agent."""
    return result.get("status") not in UNSCORED_STATUSES


def scored(results) -> list:
    """Only the runs that carry a verdict; the denominator of every pass metric."""
    return [result for result in results if is_scored(result)]


def _rate_of_status(results, status: str) -> float:
    """Fraction of attempted runs with this status."""
    total = len(results)
    if total == 0:
        return 0.0
    return sum(1 for r in results if r.get("status") == status) / total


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


def pass_hat_k_estimate(n: int, c: int, k: int) -> float:
    """Unbiased pass^k: C(c, k) / C(n, k), the chance that all of k attempts pass.

    The probability that a k-subset drawn from the cell's n scored runs contains
    no failure - the counting complement of `pass_at_k_estimate`, which asks
    whether such a subset contains no pass:

        pass@k = 1 - C(n-c, k) / C(n, k)      at least one of k passes
        pass^k =     C(c, k)   / C(n, k)      all k pass

    Named for the pass^k of Yao et al.'s tau-bench, where it measures whether an
    agent is reliable rather than merely capable.

    Undefined for k > n, where C(n, k) = 0, and NaN there for the same reason
    pass@k is: a cell with fewer runs than k carries no information about k
    attempts. No guard is needed below that: comb(c, k) is already 0 when c < k,
    so a cell that never passed k times scores 0.0 on its own.

    Two identities are worth knowing when reading a table of these:

    * pass^1 and pass@1 are the same quantity, c/n, so the k=1 column carries no
      information the pass rate does not. (They can differ in the last bit of
      floating point: pass@1 reaches c/n as 1 - (n-c)/n, this reaches it by
      exact division.)
    * pass^n is 1 exactly when c == n, so averaged over cells it is the fraction
      of cells that passed every single run - `cells_all_pass` over `n_cells`
      whenever the grid is complete. It only becomes an independent number for
      k strictly inside (1, n).
    """
    if k > n:
        return nan
    return comb(c, k) / comb(n, k)


def _cell_key(result) -> tuple:
    return (result["case_id"], result.get("version") or (result["model"], result["prompt"]))


def _cell_counts(results) -> list[tuple[int, int]]:
    """(scored runs, passes) per (case, configuration) cell - the (n, c) of each."""
    grouped = defaultdict(list)
    for result in scored(results):
        grouped[_cell_key(result)].append(result["passed"])
    return [(len(runs), sum(runs)) for runs in grouped.values()]


def _cell_pass_estimates(results, k: int) -> list[float]:
    """Per-cell pass@k estimates, one per (case, configuration) cell.

    NaN entries mark cells with fewer than k runs. Kept in the list so callers
    can distinguish "no cell supports k" from "no cells at all".
    """
    return [pass_at_k_estimate(n, c, k) for n, c in _cell_counts(results)]


def _cell_pass_hat_estimates(results, k: int) -> list[float]:
    """Per-cell pass^k estimates, with NaN on the same cells pass@k loses."""
    return [pass_hat_k_estimate(n, c, k) for n, c in _cell_counts(results)]


def pass_at_k_support(results, k: int) -> tuple[int, int]:
    """(cells that can support k attempts, total cells).

    Covers pass^k as well as pass@k: both are undefined on exactly the cells
    with fewer than k scored runs, so one support count describes both.

    Partial coverage means some cell has fewer than k scored runs - normally
    because generations or judge calls errored out and left the cell short.
    That is an integrity problem, not a result, so it is surfaced alongside the
    metric rather than averaged away.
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


def calculate_pass_hat_k(results, k: int) -> float:
    """Mean per-cell pass^k over the cells that can support k."""
    estimates = [est for est in _cell_pass_hat_estimates(results, k) if not isnan(est)]
    if not estimates:
        return nan
    return sum(estimates) / len(estimates)


# pooled rates


def calculate_pass_rate(results) -> float:
    """Passes over scored runs, pooled across whatever scope `results` covers.

    Pooling is what distinguishes this from pass@1: an unequal grid weights the
    cells with more runs more heavily. See the module docstring.
    """
    usable = scored(results)
    if not usable:
        return 0.0
    return sum(r["passed"] for r in usable) / len(usable)


def calculate_warn_rate(results) -> float:
    """Fraction of scored runs that passed but drifted."""
    usable = scored(results)
    if not usable:
        return 0.0
    return sum(1 for r in usable if r.get("status") == "warn") / len(usable)


def calculate_no_response_rate(results) -> float:
    """Fraction of attempted runs the agent did not answer."""
    return _rate_of_status(results, "no_response")


def calculate_error_rate(results) -> float:
    """Fraction of attempted runs the evaluator could not score. """
    return _rate_of_status(results, "error")


def calculate_truncation_rate(results) -> float:
    """Fraction of runs the tool-loop turn cap cut off mid-investigation.

    A cell with a non-zero rate here is not comparable to one without: a
    truncated trace is a lower bound on what the agent would have spent, so its
    tool counts understate and its answer came from the forced-answer path.
    """
    known = [r for r in results if "tool_steps_exhausted" in r]
    if not known:
        return nan
    return sum(1 for r in known if r["tool_steps_exhausted"]) / len(known)
