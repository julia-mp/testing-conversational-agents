"""Join a frozen generation set to its evaluation, with integrity gates.

Produces one record per run - the substrate every later metric is computed
from. The join exists because the two halves of a run live in different files
and neither is sufficient alone: tokens and the tool trace are only in the raw
generation, the checks are only in the evaluation.

The gates are the point of this module as much as the join is. Every metric
downstream assumes a complete, consistent grid; when that assumption breaks the
metrics do not error, they quietly shift meaning - a cell that lost runs makes
pass@k unreliable, and an evaluation scored against superseded generations
reports checks that no longer describe the text they are attributed to. Both
failures are silent by construction, so they are checked here, once, loudly.

The gates fall into two kinds, and only one of them is optional:

* completeness - runs are missing (an unjoined row, a short cell, an absent
  cell). The grid is smaller than declared, which shrinks a denominator.
  Tolerable while exploring a partial set, so `allow_incomplete` downgrades
  these to a warning.
* consistency - the runs that are here describe something other than what they
  claim (an evaluation scored against superseded text, a case id the suite no
  longer contains). Nothing downstream can be trusted, and no smaller-but-
  honest reading of the data exists, so these always raise.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_test_cases
from metrics.config import MetricsConfig
from metrics.estimators import is_scored

# Fields carried from each side of the join. `response` is deliberately taken
# from the raw side: it is the generation of record, and comparing it to the
# processed copy is what detects a stale evaluation.
_RAW_FIELDS = (
    "experiment", "agent", "version", "model", "prompt", "case_id",
    "run_number", "response", "input_tokens", "output_tokens",
    "tool_calls", "timestamp",
)
_PROCESSED_FIELDS = (
    "status", "passed", "checks", "warnings", "evaluator_checks", "judge_details",
    "error",
)

_MAX_REPORTED = 10


class IntegrityError(Exception):
    """Raised when the joined dataset violates an assumption the metrics need."""


def _read_jsonl(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _key(row: dict) -> tuple[str, str, int]:
    return (row["version"], row["case_id"], row["run_number"])


def _summarize(label: str, items: list, total: int | None = None) -> str:
    """One problem line, truncated so a systemic failure stays readable."""
    shown = ", ".join(str(item) for item in sorted(items)[:_MAX_REPORTED])
    count = len(items) if total is None else total
    suffix = f" (+{count - _MAX_REPORTED} more)" if count > _MAX_REPORTED else ""
    return f"{label}: {count} -> {shown}{suffix}"


def _check_join(raw_by_key: dict, processed_by_key: dict) -> list[str]:
    problems = []
    missing_eval = set(raw_by_key) - set(processed_by_key)
    orphan_eval = set(processed_by_key) - set(raw_by_key)
    if missing_eval:
        problems.append(_summarize("generations with no evaluation", list(missing_eval)))
    if orphan_eval:
        problems.append(_summarize("evaluations with no generation", list(orphan_eval)))
    return problems


def _check_responses_match(raw_by_key: dict, processed_by_key: dict) -> list[str]:
    """Catch an evaluation scored against a superseded generation."""
    stale = [
        key for key, raw in raw_by_key.items()
        if key in processed_by_key
        and (raw.get("response") or "") != (processed_by_key[key].get("response") or "")
    ]
    if not stale:
        return []
    by_version = Counter(version for version, _, _ in stale)
    return [
        _summarize("evaluations scored against a different generation", stale),
        f"  affected versions: {dict(by_version)}",
    ]


def _check_cells_complete(records: list[dict], runs_per_cell: int) -> list[str]:
    counts = Counter((r["version"], r["case_id"]) for r in records)
    short = [f"{v}/{c}={n}" for (v, c), n in counts.items() if n != runs_per_cell]
    if not short:
        return []
    return [_summarize(f"cells without exactly {runs_per_cell} runs", short)]


def _check_cells_scored(records: list[dict], runs_per_cell: int) -> list[str]:
    """Catch a cell that is full but under-measured."""
    counts: Counter = Counter()
    for record in records:
        if is_scored(record):
            counts[(record["version"], record["case_id"])] += 1
    cells = {(r["version"], r["case_id"]) for r in records}
    short = [
        f"{v}/{c}={counts[(v, c)]}"
        for (v, c) in cells
        if counts[(v, c)] != runs_per_cell
    ]
    if not short:
        return []
    return [
        _summarize(
            f"cells with fewer than {runs_per_cell} scored runs (unscored excluded)",
            short,
        )
    ]


def _check_cells_present(records: list[dict]) -> list[str]:
    """Catch a (version, case) cell that is absent rather than short."""
    present = {(r["version"], r["case_id"]) for r in records}
    absent = [
        f"{version}/{case_id}"
        for version in sorted({r["version"] for r in records})
        for case_id in sorted({r["case_id"] for r in records})
        if (version, case_id) not in present
    ]
    if not absent:
        return []
    return [_summarize("cells with no runs at all", absent)]


def _suite_coverage_note(records: list[dict], cases_by_id: dict) -> str | None:
    """Suite cases this set never covers - a note, not a violation.

    Covering a subset of the suite is a legitimate frozen set, so this does not
    gate. It is printed because the resulting rates must be reported against the
    cases actually run, not against the size of the suite on disk.
    """
    uncovered = sorted(set(cases_by_id) - {r["case_id"] for r in records})
    if not uncovered:
        return None
    return _summarize("suite cases not covered by this set", uncovered)


def _check_case_coverage(records: list[dict], cases_by_id: dict) -> list[str]:
    unknown = {r["case_id"] for r in records} - set(cases_by_id)
    if not unknown:
        return []
    return [_summarize("case ids absent from the agent's suite", list(unknown))]


def _check_rate_consistency(records: list[dict]) -> list[str]:
    """Backstop on the cell-completeness gate.

    The pooled pass rate weights every scored run equally; pass@1 averages
    per-cell rates. Equal scored-run counts make the two identical, so a
    divergence means a cell is short in a way the count-based gates somehow
    missed. One direction only: unequal cells can still
    agree by coincidence (an all-pass grid gives 1.0 either way), so this catches
    a missed short cell without ever proving there isn't one.

    Both sides must partition the runs the same way for the comparison to mean
    anything. pass@1 cells come from `estimators._cell_key`, which keys
    on (case_id, version) - the same cell the completeness gates count.
    """
    from metrics.estimators import calculate_pass_at_k, calculate_pass_rate

    if not records:
        return []
    pooled = calculate_pass_rate(records)
    per_cell = calculate_pass_at_k(records, 1)
    if abs(pooled - per_cell) < 1e-9:
        return []
    return [
        f"pooled pass_rate ({pooled:.4f}) != pass@1 ({per_cell:.4f}); "
        "cells have unequal run counts"
    ]


def load_run_records(
    config: MetricsConfig,
    allow_incomplete: bool = False,
) -> list[dict]:
    """Join generations to evaluations and return one record per run.

    Raises IntegrityError listing every violation found, rather than the first.
    `allow_incomplete` downgrades the completeness gates to a printed warning,
    for exploratory runs over a partial set; the consistency gates still raise
    (see the module docstring for why the two are not waived together).
    """
    raw_rows = _read_jsonl(config.raw)
    processed_rows = _read_jsonl(config.processed)
    raw_by_key = {_key(r): r for r in raw_rows}
    processed_by_key = {_key(r): r for r in processed_rows}

    for label, rows, by_key in (
        ("raw", raw_rows, raw_by_key),
        ("processed", processed_rows, processed_by_key),
    ):
        if len(rows) != len(by_key):
            raise IntegrityError(
                f"{label} file has duplicate (version, case_id, run_number) keys: "
                f"{len(rows)} rows, {len(by_key)} distinct keys"
            )

    cases_by_id = {case.id: case for case in load_test_cases(config.agent)}

    records = []
    for key in sorted(raw_by_key.keys() & processed_by_key.keys()):
        raw, processed = raw_by_key[key], processed_by_key[key]
        case = cases_by_id.get(raw["case_id"])
        record = {field: raw.get(field) for field in _RAW_FIELDS}
        record.update({field: processed.get(field) for field in _PROCESSED_FIELDS})
        record["category"] = case.category if case else None
        record["difficulty"] = case.difficulty if case else None
        record["request_type"] = (case.metadata or {}).get("request_type") if case else None
        records.append(record)

    # _check_rate_consistency is a backstop on cell completeness, not a
    # consistency gate in the sense above - it only ever fires on unequal cells.
    completeness = (
        _check_join(raw_by_key, processed_by_key)
        + _check_cells_present(records)
        + _check_cells_complete(records, config.runs_per_cell)
        + _check_cells_scored(records, config.runs_per_cell)
        + _check_rate_consistency(records)
    )
    consistency = (
        _check_responses_match(raw_by_key, processed_by_key)
        + _check_case_coverage(records, cases_by_id)
    )

    note = _suite_coverage_note(records, cases_by_id)
    if note:
        print(f"[metrics][note] {note}")

    if completeness or consistency:
        # Both kinds are reported together even when only one of them is fatal:
        # a partial set is usually diagnosed from the whole picture at once.
        message = (
            f"integrity gates failed for '{config.name}'\n"
            f"  raw       : {config.raw}\n"
            f"  processed : {config.processed}\n"
            + "\n".join(f"  {p}" for p in consistency + completeness)
        )
        if consistency:
            if allow_incomplete:
                message += (
                    "\n  (allow_incomplete waives only the completeness gates; "
                    "the consistency problems listed first are not waivable)"
                )
            raise IntegrityError(message)
        if not allow_incomplete:
            raise IntegrityError(message)
        print(f"[metrics][warn] {message}")

    return records


def cells(records: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """Group records into (version, case_id) cells - the repeated-run unit."""
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for record in records:
        grouped[(record["version"], record["case_id"])].append(record)
    return dict(grouped)
