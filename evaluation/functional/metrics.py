import json
from collections import defaultdict
from pathlib import Path

def load_processed_results(experiment_name: str):
    path = (
        Path("storage/processed")
        / f"{experiment_name}.jsonl"
    )
    results = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            results.append(json.loads(line))
    return results

def calculate_approval_rate(results):
    total = len(results)
    if total == 0:
        return 0.0
    passed = sum(
        r["passed"]
        for r in results
    )
    return passed / total

def calculate_pass_at_k(results):
    grouped = defaultdict(list)
    for result in results:
        key = (
            result["case_id"],
            result["model"],
            result["prompt"],
        )
        grouped[key].append(
            result["passed"]
        )

    solved_cases = sum(
        any(runs)
        for runs in grouped.values()
    )

    total_cases = len(grouped)
    if total_cases == 0:
        return 0.0
    return solved_cases / total_cases

def aggregate_by_prompt(results):
    grouped = defaultdict(list)
    for result in results:
        grouped[
            result["prompt"]
        ].append(result)
    aggregated = {}
    for prompt, prompt_results in grouped.items():
        aggregated[prompt] = {
            "approval_rate":
                calculate_approval_rate(
                    prompt_results
                ),
            "pass_at_k":
                calculate_pass_at_k(
                    prompt_results
                ),
        }
    return aggregated

def aggregate_by_model(results):
    grouped = defaultdict(list)
    for result in results:
        grouped[result["model"]].append(result)
    aggregated = {}
    for model, model_results in grouped.items():
        aggregated[model] = {
            "approval_rate":
                calculate_approval_rate(
                    model_results
                ),
            "pass_at_k":
                calculate_pass_at_k(
                    model_results
                ),
        }
    return aggregated

def count_failed_checks(results):
    failed_checks = defaultdict(int)
    for result in results:
        for check_name,passed in result["checks"].items():
            if not passed:
                failed_checks[check_name] += 1
    return dict(failed_checks)


def generate_metrics_report(
    experiment_name: str,
):
    results = load_processed_results(experiment_name)

    report = {
        "experiment": experiment_name,
        "overall": {
            "approval_rate":
                calculate_approval_rate(
                    results
                ),

            "pass_at_k":
                calculate_pass_at_k(
                    results
                ),
        },
        "by_prompt":
            aggregate_by_prompt(
                results
            ),
        "by_model":
            aggregate_by_model(
                results
            ),
        "failed_checks":
            count_failed_checks(
                results
            ),
    }

    output_dir = Path(
        "storage/reports"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_path = (
        output_dir
        / f"{experiment_name}.json"
    )

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report

if __name__ == "__main__":

    report = generate_metrics_report("code_prompt_comparison_20260524_223312")
    print(json.dumps(report, indent=2))
