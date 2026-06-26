import json
from collections import defaultdict
from math import comb
from pathlib import Path

from metrics.similarity import enrich_with_similarity, mean_similarity
from core.loaders import load_test_cases
from core.storage import load_processed_results

K_VALUES = (1, 3, 5)

def _pass_at_k_estimate(n: int, c: int, k: int) -> float:
    # Chen et al. 2021 estimator: 1 - C(n-c, k) / C(n, k)
    if n - c < k:
        return 1.0
    return 1.0 - comb(n - c, k) / comb(n, k)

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
    grouped = defaultdict(list)
    for result in results:
        key = (result["case_id"], result["model"], result["prompt"])
        grouped[key].append(result["passed"])
    if not grouped:
        return 0.0
    estimates = [
        _pass_at_k_estimate(len(runs), sum(runs), k)
        for runs in grouped.values()
    ]
    return sum(estimates) / len(estimates)

def _aggregated_metrics(results) -> dict:
    metrics: dict = {
        "approval_rate": calculate_approval_rate(results),
        "warn_rate": calculate_warn_rate(results),
        **{f"pass_at_{k}": calculate_pass_at_k(results, k) for k in K_VALUES},
    }
    sim = mean_similarity(results)
    if sim is not None:
        metrics["reference_similarity"] = sim
    return metrics

def _aggregate_by(results, key, agg=None):
    if agg is None:
        agg = _aggregated_metrics
    grouped = defaultdict(list)
    for result in results:
        k = key(result) if callable(key) else result.get(key)
        if k is not None:
            grouped[k].append(result)
    return {k: agg(group) for k, group in grouped.items()}

def _case_metrics(group) -> dict:
    n = len(group)
    c = sum(r["passed"] for r in group)
    return {"n": n, "c": c, "pass_rate": c / n}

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
        **{f"pass_at_{k}": calculate_pass_at_k(group, k) for k in K_VALUES},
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
            **{f"pass_at_{k}": calculate_pass_at_k(results, k) for k in K_VALUES},
        },
        "by_evaluator": evaluator_stats(results),
        "by_version": _aggregate_by(results, "version", _group_stats),
        "by_model": _aggregate_by(results, "model", _group_stats),
        "by_prompt": _aggregate_by(results, "prompt", _group_stats),
        "by_category": _aggregate_by(results, "category", _group_stats),
        "by_difficulty": _aggregate_by(results, "difficulty", _group_stats),
        "by_case": _aggregate_by(results, "case_id", _group_stats),
    }

def count_failed_checks(results) -> dict:
    failed_checks: dict[str, int] = defaultdict(int)
    for result in results:
        for check_name, passed in result["checks"].items():
            if not passed:
                failed_checks[check_name] += 1
    return dict(failed_checks)

def count_warnings(results) -> dict:
    warnings: dict[str, int] = defaultdict(int)
    for result in results:
        for warning in result.get("warnings", []):
            warnings[warning] += 1
    return dict(warnings)

def _enrich_with_case_metadata(results: list[dict], test_cases_by_id: dict) -> list[dict]:
    enriched = [dict(r) for r in results]
    for r in enriched:
        case = test_cases_by_id.get(r["case_id"])
        if case:
            r["category"] = case.category
            r["difficulty"] = case.difficulty
    return enriched

def generate_metrics_report(
    experiment_name: str,
    agent: str | None = None,
    compute_similarity: bool = True,
):
    results = load_processed_results(experiment_name)

    if agent:
        test_cases_by_id = {case.id: case for case in load_test_cases(agent)}
        if compute_similarity:
            results = enrich_with_similarity(results, test_cases_by_id)
        results = _enrich_with_case_metadata(results, test_cases_by_id)

    config_key = lambda r: f"{r['model']}/{r['prompt']}"
    report = {
        "experiment": experiment_name,
        "overall": _aggregated_metrics(results),
        "by_prompt": _aggregate_by(results, "prompt"),
        "by_model": _aggregate_by(results, "model"),
        "by_configuration": _aggregate_by(results, config_key),
        "by_category": _aggregate_by(results, "category"),
        "by_difficulty": _aggregate_by(results, "difficulty"),
        "by_case": _aggregate_by(results, lambda r: f"{r['case_id']}/{r['model']}/{r['prompt']}", _case_metrics),
        "failed_checks": count_failed_checks(results),
        "failed_checks_by_configuration": _aggregate_by(results, config_key, count_failed_checks),
        "warnings": count_warnings(results),
        "warnings_by_configuration": _aggregate_by(results, config_key, count_warnings),
    }

    output_dir = Path("storage/reports")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{experiment_name}.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report
