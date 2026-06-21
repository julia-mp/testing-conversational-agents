import json
from collections import defaultdict
from math import comb
from pathlib import Path

from evaluation.functional.similarity import enrich_with_similarity, mean_similarity
from experiments.loaders import load_test_cases
from experiments.storage import load_processed_results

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

def count_failed_checks(results) -> dict:
    failed_checks: dict[str, int] = defaultdict(int)
    for result in results:
        for check_name, passed in result["checks"].items():
            if not passed:
                failed_checks[check_name] += 1
    return dict(failed_checks)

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
    }

    output_dir = Path("storage/reports")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{experiment_name}.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report
