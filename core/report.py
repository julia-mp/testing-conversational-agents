"""Console presentation for the runner.

Single home for the orchestration log lines printed during generation and
evaluation, plus the end-of-run summary tables. Keep formatting (f-strings,
`[tag]` prefixes, truncation, table layout) here so the runner stays pure
orchestration + IO and all metric *computation* stays in functional_metrics.
`print_summary` only renders the dict that `metrics.build_summary` produces.
"""

from models import Case, AgentVersion, ExecutionResult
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


def _format_pass_at_k(stats: dict, k: int) -> str:
    """Render one pass@k value, flagging cells that could not support it.

    pass@k is NaN when no cell has k runs, and averaged over a partial set of
    cells when only some do. Both cases are integrity signals (a cell loses runs
    when generations error out), so neither is printed as a bare percentage.
    """
    value = stats[f"pass_at_{k}"]
    text = "n/a" if value != value else f"{value * 100:.1f}%"
    supported = stats.get("pass_at_k_cells", {}).get(k)
    total = stats.get("cells")
    if supported is not None and total and supported < total:
        text += f"  [{supported}/{total} cells; rest have n<{k}]"
    return text


def _print_pass_at_k(title: str, store: dict) -> None:
    print(f"\n{title}")
    print("-" * 60)
    for k in K_VALUES:
        print(f"\n  Pass@{k}")
        for group, stats in sorted(store.items()):
            print(f"  {group:<28}{_format_pass_at_k(stats, k)}")


def _common_prefix(names: list[str]) -> str:
    """Longest shared `word_` prefix, so version labels can be shortened to the
    part that actually varies without truncating anything meaningful."""
    if len(names) < 2:
        return ""
    first, last = min(names), max(names)
    cut = 0
    for i, char in enumerate(first[: len(last)]):
        if char != last[i]:
            break
        if char == "_":
            cut = i + 1
    return first[:cut]


def _matrix_cell(counts: dict | None) -> str:
    """One cell: passed/total, with `+N` marking how many of those passes
    carried a drift warning. A cell with no runs reads as `-` rather than 0/0,
    which would look like a failure."""
    if not counts or not counts["total"]:
        return "-"
    text = f"{counts['passed']}/{counts['total']}"
    if counts["warned"]:
        text += f"+{counts['warned']}"
    return text


def print_case_version_matrix(matrix: dict, max_width: int = 100) -> None:
    """Render the (version x case) grid, wrapping columns into chunks that fit
    the terminal so a wide suite stays readable instead of line-wrapping into
    noise."""
    if not matrix:
        return
    versions = sorted(matrix)
    cases = sorted({case_id for row in matrix.values() for case_id in row})
    if not cases:
        return

    prefix = _common_prefix(versions)
    labels = {v: (v[len(prefix):] or v) for v in versions}
    label_width = max(len(text) for text in labels.values()) + 2

    cell_width = max(
        max(len(case_id) for case_id in cases),
        max(
            (len(_matrix_cell(matrix[v].get(c))) for v in versions for c in cases),
            default=3,
        ),
    ) + 2
    per_chunk = max(1, (max_width - label_width) // cell_width)

    print("\nBY VERSION x CASE")
    print("-" * 60)
    print("  cell = passed/runs, +N = N of those passed with warnings (drift)")
    if prefix:
        print(f"  version prefix '{prefix}' omitted")

    for start in range(0, len(cases), per_chunk):
        chunk = cases[start:start + per_chunk]
        print()
        print(" " * label_width + "".join(f"{c:<{cell_width}}" for c in chunk))
        for version in versions:
            cells = "".join(
                f"{_matrix_cell(matrix[version].get(c)):<{cell_width}}" for c in chunk
            )
            print(f"{labels[version]:<{label_width}}{cells}")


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
        print(f"Pass@{k:<2} {_format_pass_at_k(overall, k)}")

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

    print_case_version_matrix(summary.get("by_case_version", {}))
