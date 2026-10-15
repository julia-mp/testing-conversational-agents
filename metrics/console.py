"""The runner's end-of-run console summary.

It is a live preview of a single run: the grouped views that are worth seeing while
the experiment is still fresh, computed in memory with no joining and no
artifacts written.
"""

from collections import defaultdict

from metrics.aggregate import evaluator_stats
from metrics.estimators import (
    K_VALUES,
    _cell_pass_estimates,
    calculate_error_rate,
    calculate_no_response_rate,
    calculate_pass_at_k,
    calculate_pass_hat_k,
    calculate_pass_rate,
    calculate_warn_rate,
    pass_at_k_support,
    scored,
)


def _pass_at_k_block(group) -> dict:
    """pass@k and pass^k for every k, plus the cell coverage behind them."""
    supported = {k: pass_at_k_support(group, k)[0] for k in K_VALUES}
    return {
        **{f"pass_at_{k}": calculate_pass_at_k(group, k) for k in K_VALUES},
        **{f"pass_hat_{k}": calculate_pass_hat_k(group, k) for k in K_VALUES},
        "pass_at_k_cells": supported,
        "cells": len(_cell_pass_estimates(group, K_VALUES[0])),
    }

def _unscored_counts(group) -> dict:
    """The two unscored statuses, counted separately."""
    return {
        "no_response": sum(1 for r in group if r.get("status") == "no_response"),
        "errored": sum(1 for r in group if r.get("status") == "error"),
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
    counts for the `BY X` tables and the pass@k fields for the pass@k views).

    `total` counts runs attempted, `scored` the ones with a verdict. Both are
    carried because every rate here divides by the second.
    """
    usable = scored(group)
    passed = sum(1 for r in usable if r["passed"])
    warned = sum(1 for r in usable if r.get("status") == "warn")
    return {
        "total": len(group),
        "scored": len(usable),
        "passed": passed,
        "warned": warned,
        **_unscored_counts(group),
        "pass_rate": passed / len(usable) if usable else 0.0,
        "no_response_rate": calculate_no_response_rate(group),
        "error_rate": calculate_error_rate(group),
        **_pass_at_k_block(group),
    }

def _cell_counts(group) -> dict:
    """Counts for one (version, case) cell. Deliberately not `_group_stats`:
    pass@k over a single cell is just that cell's estimate repeated, and the
    matrix is read as raw outcomes, not as a rate."""
    usable = scored(group)
    return {
        "total": len(group),
        "scored": len(usable),
        "passed": sum(1 for r in usable if r["passed"]),
        "warned": sum(1 for r in usable if r.get("status") == "warn"),
        "failed": sum(1 for r in usable if not r["passed"]),
        **_unscored_counts(group),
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
    usable = scored(results)
    passed = sum(1 for r in usable if r["passed"])
    return {
        "overall": {
            "total": len(results),
            "scored": len(usable),
            "passed": passed,
            "failed": len(usable) - passed,
            "warned": sum(1 for r in usable if r.get("status") == "warn"),
            **_unscored_counts(results),
            "pass_rate": calculate_pass_rate(results),
            "warn_rate": calculate_warn_rate(results),
            "no_response_rate": calculate_no_response_rate(results),
            "error_rate": calculate_error_rate(results),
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
