"""Functional-regression aggregates for the runner's end-of-run console summary.

Cell-level, config-level and drift metrics live in metrics.aggregate, which
imports the pass@k primitives from here so the two never disagree about them.
"""

from collections import defaultdict
from math import comb, isnan, nan

K_VALUES = (1, 3, 5)

def _pass_at_k_estimate(n: int, c: int, k: int) -> float:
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
        _pass_at_k_estimate(len(runs), sum(runs), k)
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

def calculate_approval_rate(results) -> float:
    total = len(results)
    if total == 0:
        return 0.0
    return sum(r["passed"] for r in results) / total

def calculate_warn_rate(results) -> float:
    total = len(results)
    if total == 0:
        return 0.0
    return sum(1 for r in results if r.get("status") == "warn") / total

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

def _pass_at_k_block(group) -> dict:
    """pass@k for every k, plus the cell coverage behind those numbers."""
    supported = {k: pass_at_k_support(group, k)[0] for k in K_VALUES}
    return {
        **{f"pass_at_{k}": calculate_pass_at_k(group, k) for k in K_VALUES},
        "pass_at_k_cells": supported,
        "cells": len(_cell_pass_estimates(group, K_VALUES[0])),
    }

def _aggregate_by(results, key, agg):
    grouped = defaultdict(list)
    for result in results:
        k = key(result) if callable(key) else result.get(key)
        if k is not None:
            grouped[k].append(result)
    return {k: agg(group) for k, group in grouped.items()}

def _group_stats(group) -> dict:
    """Per-group counts + derived rates + pass@k. Superset aggregate that
    feeds every section of the console summary (the raw passed/total/warned
    counts for the `BY X` tables and the pass@k fields for the pass@k views)."""
    total = len(group)
    passed = sum(1 for r in group if r["passed"])
    warned = sum(1 for r in group if r.get("status") == "warn")
    return {
        "total": total,
        "passed": passed,
        "warned": warned,
        "approval_rate": passed / total if total else 0.0,
        **_pass_at_k_block(group),
    }

def evaluator_stats(results) -> dict:
    """Pass/total per evaluator. An evaluator passes a run when all of its
    own checks pass, independent of the other evaluators' verdicts."""
    stats: dict[str, dict] = defaultdict(lambda: {"total": 0, "passed": 0})
    for result in results:
        for evaluator, checks in result.get("evaluator_checks", {}).items():
            stats[evaluator]["total"] += 1
            if all(checks.values()):
                stats[evaluator]["passed"] += 1
    return {
        name: {**s, "approval_rate": s["passed"] / s["total"] if s["total"] else 0.0}
        for name, s in stats.items()
    }

def _cell_counts(group) -> dict:
    """Counts for one (version, case) cell. Deliberately not `_group_stats`:
    pass@k over a single cell is just that cell's estimate repeated, and the
    matrix is read as raw outcomes, not as a rate."""
    return {
        "total": len(group),
        "passed": sum(1 for r in group if r["passed"]),
        "warned": sum(1 for r in group if r.get("status") == "warn"),
        "failed": sum(1 for r in group if not r["passed"]),
    }


def case_version_matrix(results) -> dict:
    """Per-(version, case) outcome counts - the cell-level view the aggregate
    rates are computed from.
    """
    matrix: dict[str, dict[str, dict]] = defaultdict(dict)
    grouped = defaultdict(list)
    for result in results:
        version, case_id = result.get("version"), result.get("case_id")
        if version is not None and case_id is not None:
            grouped[(version, case_id)].append(result)
    for (version, case_id), group in grouped.items():
        matrix[version][case_id] = _cell_counts(group)
    return dict(matrix)


def build_summary(results) -> dict:
    """Single computation entry point for the run-level summary the runner
    prints. Pure: takes evaluation rows, returns a structured dict. Rendering
    lives in core.report.print_summary."""
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    return {
        "overall": {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "warned": sum(1 for r in results if r.get("status") == "warn"),
            "approval_rate": calculate_approval_rate(results),
            "warn_rate": calculate_warn_rate(results),
            **_pass_at_k_block(results),
        },
        "by_evaluator": evaluator_stats(results),
        "by_version": _aggregate_by(results, "version", _group_stats),
        "by_model": _aggregate_by(results, "model", _group_stats),
        "by_prompt": _aggregate_by(results, "prompt", _group_stats),
        "by_category": _aggregate_by(results, "category", _group_stats),
        "by_difficulty": _aggregate_by(results, "difficulty", _group_stats),
        "by_case": _aggregate_by(results, "case_id", _group_stats),
        "by_case_version": case_version_matrix(results),
    }
