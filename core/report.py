"""Console presentation for the runner and the metrics phase.

Single home for the orchestration log lines printed during generation and
evaluation, plus the summary tables both phases end with. Keep formatting
(f-strings, `[tag]` prefixes, truncation, table layout) here so the callers stay
pure orchestration + IO and all metric computation stays in the metrics
package. Nothing below aggregates anything:

* `print_summary` renders the dict `metrics.console.build_summary` produces, at
  the end of a generation/evaluation run.
* `print_metrics_summary` renders the tables `run_metrics.py` has already
  written to `configs.csv` / `cases.csv` / `checks.json`, so the terminal and the
  artifacts cannot disagree.
"""

from models import Case, AgentVersion, ExecutionResult
from metrics.estimators import K_VALUES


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


def print_unscored(
    execution: ExecutionResult,
    status: str,
    message: str | None,
) -> None:
    """A run with no verdict: nothing was generated, or nothing could score it."""
    print(
        f"[{status}] case_id={execution.case_id} "
        f"run={execution.run_number} "
        f"version={execution.version} "
        f"model={execution.model}"
    )
    print(f"[{status}] {_truncate_text(message or '', 300)}")


def print_evaluation_counts(
    evaluated: int,
    no_responses: int,
    skipped_invalid_case: int,
    token_limit: int = 0,
) -> None:
    print(
        f"[evaluate] evaluated={evaluated} "
        f"no_responses={no_responses} "
        f"token_limit_fails={token_limit} "
        f"skipped_invalid_case={skipped_invalid_case}"
    )


def _print_stats_section(title: str, store: dict, sort_key=None) -> None:
    if not store:
        return
    print(f"\n{title}")
    print("-" * 60)
    items = sorted(store.items(), key=sort_key) if sort_key else sorted(store.items())
    for key, stats in items:
        scored = stats.get("scored", stats["total"])
        unscored = ""
        if stats.get("no_response"):
            unscored += f"  noresp={stats['no_response']}"
        if stats.get("errored"):
            unscored += f"  err={stats['errored']}"
        print(
            f"{key:<30}"
            f"{stats['passed']:>4}/{scored:<4}"
            f"({stats['pass_rate'] * 100:.1f}%)"
            f"  warn={stats.get('warned', 0)}"
            + unscored
        )


def _format_k_metric(stats: dict, prefix: str, k: int) -> str:
    """Render one pass@k or pass^k value, flagging cells that could not support it.

    Both are NaN when no cell has k scored runs, and averaged over a partial set
    of cells when only some do. Both are integrity signals, so neither is printed
    as a bare percentage. The cell support is shared: a cell too short for pass@k
    is too short for pass^k.
    """
    value = stats[f"{prefix}_{k}"]
    text = "n/a" if value != value else f"{value * 100:.1f}%"
    supported = stats.get("pass_at_k_cells", {}).get(k)
    total = stats.get("cells")
    if supported is not None and total and supported < total:
        text += f"  [{supported}/{total} cells; rest have n<{k}]"
    return text


def _print_pass_at_k(title: str, store: dict) -> None:
    """Both k-metrics side by side: can it pass once in k, does it pass all k."""
    print(f"\n{title}")
    print("-" * 60)
    for k in K_VALUES:
        print(f"\n  Pass@{k} / Pass^{k}")
        for group, stats in sorted(store.items()):
            print(
                f"  {group:<28}{_format_k_metric(stats, 'pass_at', k):<28}"
                f"{_format_k_metric(stats, 'pass_hat', k)}"
            )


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
    """One cell: passed/scored, with `+N` marking how many of those passes
    carried a drift warning, `?N` how many runs produced nothing and `!N` how
    many could not be scored. A cell with no runs reads as `-` rather than 0/0,
    which would look like a failure."""
    if not counts or not counts["total"]:
        return "-"
    scored = counts.get("scored", counts["total"])
    text = f"{counts['passed']}/{scored}" if scored else "0/0"
    if counts["warned"]:
        text += f"+{counts['warned']}"
    if counts.get("no_response"):
        text += f"?{counts['no_response']}"
    if counts.get("errored"):
        text += f"!{counts['errored']}"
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
    print(
        "  cell = passed/scored runs, +N = N of those passed with warnings "
        "(drift), ?N = N runs with no response, !N = N runs the evaluator "
        "could not score"
    )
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
    """Render the structured summary from metrics.console.build_summary. Presentation
    only — no aggregation happens here."""
    overall = summary["overall"]

    print("\n" + "=" * 60)
    print("EXPERIMENT SUMMARY")
    print("=" * 60)
    print(f"Total evaluations : {overall['total']}")
    print(f"Scored            : {overall['scored']}  (runs with a verdict)")
    print(f"Passed            : {overall['passed']}")
    print(f"Failed            : {overall['failed']}")
    print(f"Warned            : {overall['warned']}  (passed-but-drifted)")
    print(f"No response       : {overall['no_response']}  (unscored: agent generated nothing)")
    print(f"Errored           : {overall['errored']}  (unscored: evaluator could not score it)")
    print(f"Pass Rate         : {overall['pass_rate'] * 100:.1f}%  (of scored)")
    print(f"Warn Rate         : {overall['warn_rate'] * 100:.1f}%  (of scored)")
    print(f"No-response Rate  : {overall['no_response_rate'] * 100:.1f}%  (of attempted)")
    print(f"Error Rate        : {overall['error_rate'] * 100:.1f}%  (of attempted)")

    print("\nPASS@K / PASS^K")
    print("-" * 60)
    print("  @k = at least one of k passes;  ^k = all k pass  (^1 is @1)")
    for k in K_VALUES:
        print(
            f"Pass@{k:<2} {_format_k_metric(overall, 'pass_at', k):<28}"
            f"Pass^{k:<2} {_format_k_metric(overall, 'pass_hat', k)}"
        )

    _print_stats_section("BY EVALUATOR", summary["by_evaluator"])
    _print_stats_section("BY VERSION", summary["by_version"])
    _print_stats_section("BY MODEL", summary["by_model"])
    _print_stats_section("BY PROMPT", summary["by_prompt"])
    _print_stats_section("BY CATEGORY", summary["by_category"])
    _print_stats_section("BY DIFFICULTY", summary["by_difficulty"])

    _print_pass_at_k("PASS@K / PASS^K BY VERSION", summary["by_version"])
    _print_pass_at_k("PASS@K / PASS^K BY PROMPT", summary["by_prompt"])

    _print_stats_section(
        "BY TEST CASE",
        summary["by_case"],
        sort_key=lambda item: item[1]["pass_rate"],
    )

    print_case_version_matrix(summary.get("by_case_version", {}))


# metrics phase


def _pct(value) -> str:
    if value is None or value != value:
        return "n/a"
    return f"{value * 100:.1f}%"


def _fixed(digits: int):
    def formatter(value) -> str:
        if value is None or value != value:
            return "n/a"
        return f"{value:.{digits}f}"
    return formatter


def _usd(value) -> str:
    if value is None or value != value:
        return "n/a"
    return f"${value:,.4f}"


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


# (header, config-row key, formatter)
_CONFIG_COLUMNS = (
    ("pass", "pass_rate", _pct),
    ("noresp", "no_response_rate", _pct),
    ("err", "error_rate", _pct),
    ("p@1", "pass_at_1", _pct),
    ("p@3", "pass_at_3", _pct),
    ("p@5", "pass_at_5", _pct),
    ("p^2", "pass_hat_2", _pct),
    ("p^3", "pass_hat_3", _pct),
    ("p^5", "pass_hat_5", _pct),
    ("flak", "flakiness_gap", _fixed(3)),
    ("rel", "reliability_gap", _fixed(3)),
    ("agree", "check_agreement", _fixed(3)),
    ("sem", "response_semantic_stability", _fixed(3)),
    ("ast=", "ast_equivalence_rate", _fixed(3)),
    ("ast~", "ast_shape_similarity", _fixed(3)),
    ("words", "response_words_mean", _fixed(1)),
    ("$/run", "cost_usd_mean", _fixed(4)),
)

# Columns an agent may have no measurement for at all: dropped entirely rather
# than printed as a column of n/a.
_OPTIONAL_COLUMNS = {
    "pass_at_5",
    "pass_hat_5",
    "response_semantic_stability",
    "ast_equivalence_rate",
    "ast_shape_similarity",
}
_NUM_WIDTH = 9


def _measured(configs: list[dict], key: str) -> bool:
    """True if any config carries a real number for this key."""
    return any(
        config.get(key) is not None and config.get(key) == config.get(key)
        for config in configs
    )


def _print_config_table(configs: list[dict]) -> None:
    """Versions ranked by pass rate, with the drift columns alongside."""
    if not configs:
        return
    columns = [
        column
        for column in _CONFIG_COLUMNS
        if column[1] not in _OPTIONAL_COLUMNS or _measured(configs, column[1])
    ]
    prefix = _common_prefix([config["version"] for config in configs])
    labels = {
        config["version"]: (config["version"][len(prefix):] or config["version"])
        for config in configs
    }
    label_width = max(len(text) for text in labels.values()) + 2

    print("\nBY VERSION")
    print("-" * 60)
    if prefix:
        print(f"  version prefix '{prefix}' omitted")
    header = "".join(f"{name:>{_NUM_WIDTH}}" for name, _, _ in columns)
    print(" " * label_width + header + f"{'P/M/F':>9}")

    for config in sorted(configs, key=lambda c: -c["pass_rate"]):
        cells = "".join(
            f"{formatter(config.get(key)):>{_NUM_WIDTH}}"
            for _, key, formatter in columns
        )
        pmf = (
            f"{config['cells_all_pass']}/{config['cells_mixed']}"
            f"/{config['cells_all_fail']}"
        )
        print(f"{labels[config['version']]:<{label_width}}{cells}{pmf:>9}")
    print("  P/M/F = cells all-pass / mixed / all-fail")
    print("  p@k = at least one of k passes; p^k = all k pass (p^1 is p@1)")
    gap_ks = sorted({config["gap_k"] for config in configs if "gap_k" in config})
    if gap_ks:
        n = "/".join(str(k) for k in gap_ks)
        print(f"  flak = p@{n} - p@1; rel = p@1 - p^{n} (p^n = all-pass cells)")
    if _measured(configs, "response_semantic_stability"):
        print("  sem = intra-cell response similarity, comparable across versions only")
    if _measured(configs, "ast_equivalence_rate"):
        print("  ast= / ast~ = intra-cell structural equivalence rate / shape similarity")


def _print_case_table(cases: list[dict], limit: int = 10) -> None:
    """Cases ranked hardest first, with the oracle-suspect ones called out."""
    if not cases:
        return
    imperfect = sorted(
        (case for case in cases if case["pass_rate"] < 1.0),
        key=lambda case: case["pass_rate"],
    )
    perfect = [case["case_id"] for case in cases if case["pass_rate"] >= 1.0]

    print("\nHARDEST CASES")
    print("-" * 60)
    for case in imperfect[:limit]:
        all_fail = (
            f"all-fail in {case['cells_all_fail']}/{case['n_cells']} versions"
            if case["cells_all_fail"] else ""
        )
        check = case.get("top_failed_check") or ""
        print(
            f"{case['case_id']:<10}{_pct(case['pass_rate']):>7}   "
            f"{all_fail:<28}{check[:40]}"
        )
    if len(imperfect) > limit:
        print(f"  {len(imperfect) - limit} more below 100% - full ranking in cases.csv")
    if perfect:
        print(f"  {_plural(len(perfect), 'case')} passed on every run: {', '.join(perfect)}")

    suspect = [case["case_id"] for case in cases if case["fails_on_every_version"]]
    if suspect:
        print(
            f"  [review] {_plural(len(suspect), 'case')} fail on every version - "
            f"check the oracle before the agent: {', '.join(suspect)}"
        )


def _print_check_queue(checks: dict, limit: int = 10) -> None:
    """The oracle review queue: which families of check are producing failures,
    and whether any check never passed at all."""
    families = checks.get("by_family") or {}
    print("\nORACLE REVIEW QUEUE")
    print("-" * 60)
    if not families:
        print("  no check failed on any run")
        return
    for name, stats in list(families.items())[:limit]:
        counts = f"{stats['failed']}/{stats['runs']}"
        print(
            f"{name:<30}{counts:>11}{_pct(stats['fail_rate']):>8}"
            f"  {_plural(stats['cells_failed'], 'cell')}"
        )
    if len(families) > limit:
        print(
            f"  {len(families) - limit} more families - full inventory in checks.json"
        )

    never = [
        (name, stats)
        for name, stats in (checks.get("by_check") or {}).items()
        if stats["never_passed"]
    ]
    if not never:
        print("  no check failed every time it ran")
        return
    print(f"  [review] {_plural(len(never), 'check')} never passed anywhere it ran:")
    for name, stats in never[:limit]:
        print(f"    {stats['failed']}/{stats['runs']} runs, "
              f"{stats['cells_failed']} cells | {name[:60]}")
    if len(never) > limit:
        print(f"    {len(never) - limit} more - see checks.json")


def print_metrics_summary(
    configs: list[dict],
    cases: list[dict],
    checks: dict,
    *,
    experiment: str,
    agent: str,
    runs_per_cell: int,
) -> None:
    """Render the metrics phase's tables. Counts are derived from the rows
    themselves rather than passed in.
    """
    print("\n" + "=" * 60)
    print(f"METRICS SUMMARY   {experiment} ({agent})")
    print("=" * 60)
    print(
        f"runs={sum(c['n_runs'] for c in configs)}  "
        f"cells={sum(c['n_cells'] for c in configs)}  "
        f"configs={len(configs)}  cases={len(cases)}  "
        f"runs_per_cell={runs_per_cell}"
    )
    # Only when every configuration could be priced
    totals = [config.get("cost_usd_total") for config in configs]
    if configs and all(total is not None for total in totals):
        print(f"cost={_usd(sum(totals))} total across all configurations")

    _print_config_table(configs)
    _print_case_table(cases)
    _print_check_queue(checks)
