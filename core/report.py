"""Console presentation for the runner.

Single home for the orchestration log lines printed during generation and
evaluation, plus the end-of-run summary tables. Keep formatting (f-strings,
`[tag]` prefixes, truncation, table layout) here so the runner stays pure
orchestration + IO and all metric *computation* stays in functional_metrics.
`print_summary` only renders the dict that `metrics.build_summary` produces.
"""

from models import Case, ExecutionResult
from models.agent_version import AgentVersion
from metrics.functional_metrics import K_VALUES


def _truncate_text(text: str, max_chars: int = 800) -> str:
    stripped = text.strip()
    if len(stripped) <= max_chars:
        return stripped
    return stripped[:max_chars] + "\n... [truncated]"


def print_generation_progress(
    case: Case,
    version: AgentVersion,
    run_number: int,
) -> None:
    print(
        f"[generate][{case.id}] "
        f"version={version.name} "
        f"model={version.model} "
        f"prompt={version.prompt} "
        f"run={run_number}"
    )


def print_evaluation_warning(
    execution: ExecutionResult,
    warnings: list[str],
) -> None:
    print(
        f"[warn] case_id={execution.case_id} "
        f"run={execution.run_number} "
        f"version={execution.version} "
        f"warnings=" + ", ".join(warnings)
    )


def print_evaluation_failure(
    execution: ExecutionResult,
    checks: dict[str, bool],
) -> None:
    failed_checks = [name for name, passed in checks.items() if not passed]
    print(
        f"[fail] case_id={execution.case_id} "
        f"run={execution.run_number} "
        f"version={execution.version} "
        f"model={execution.model} "
        f"prompt={execution.prompt}"
    )
    print("[fail] failed_checks=" + ", ".join(failed_checks))
    # print("[fail] output:")
    # print(_truncate_text(execution.response))


def print_evaluation_counts(
    evaluated: int,
    skipped_with_error: int,
    skipped_invalid_case: int,
) -> None:
    print(
        f"[evaluate] evaluated={evaluated} "
        f"skipped_with_error={skipped_with_error} "
        f"skipped_invalid_case={skipped_invalid_case}"
    )


def _print_stats_section(title: str, store: dict, sort_key=None) -> None:
    if not store:
        return
    print(f"\n{title}")
    print("-" * 60)
    items = sorted(store.items(), key=sort_key) if sort_key else sorted(store.items())
    for key, stats in items:
        print(
            f"{key:<30}"
            f"{stats['passed']:>4}/{stats['total']:<4}"
            f"({stats['approval_rate'] * 100:.1f}%)"
            f"  warn={stats.get('warned', 0)}"
        )


def _print_pass_at_k(title: str, store: dict) -> None:
    print(f"\n{title}")
    print("-" * 60)
    for k in K_VALUES:
        print(f"\n  Pass@{k}")
        for group, stats in sorted(store.items()):
            print(f"  {group:<28}{stats[f'pass_at_{k}'] * 100:.1f}%")


def print_summary(summary: dict) -> None:
    """Render the structured summary from metrics.build_summary. Presentation
    only — no aggregation happens here."""
    overall = summary["overall"]

    print("\n" + "=" * 60)
    print("EXPERIMENT SUMMARY")
    print("=" * 60)
    print(f"Total evaluations : {overall['total']}")
    print(f"Passed            : {overall['passed']}")
    print(f"Failed            : {overall['failed']}")
    print(f"Warned            : {overall['warned']}  (passed-but-drifted)")
    print(f"Approval Rate     : {overall['approval_rate'] * 100:.1f}%")
    print(f"Warn Rate         : {overall['warn_rate'] * 100:.1f}%")

    print("\nPASS@K")
    print("-" * 60)
    for k in K_VALUES:
        print(f"Pass@{k:<2} {overall[f'pass_at_{k}'] * 100:.1f}%")

    _print_stats_section("BY EVALUATOR", summary["by_evaluator"])
    _print_stats_section("BY VERSION", summary["by_version"])
    _print_stats_section("BY MODEL", summary["by_model"])
    _print_stats_section("BY PROMPT", summary["by_prompt"])
    _print_stats_section("BY CATEGORY", summary["by_category"])
    _print_stats_section("BY DIFFICULTY", summary["by_difficulty"])

    _print_pass_at_k("PASS@K BY VERSION", summary["by_version"])
    _print_pass_at_k("PASS@K BY PROMPT", summary["by_prompt"])

    _print_stats_section(
        "BY TEST CASE",
        summary["by_case"],
        sort_key=lambda item: item[1]["approval_rate"],
    )
