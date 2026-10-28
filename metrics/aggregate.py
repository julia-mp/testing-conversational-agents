"""Cell- and config-level aggregation.

Two levels above the per-run table:

* cell = (version, case_id), the repeated-run unit. Everything that is only
  definable across repetitions lives here: variance, agreement, stability.
* config = version, the thing under test.

NaN means "not measurable here" and is never averaged into anything: a cell
with fewer runs than k contributes no pass@k, a cell that called no tools
contributes no trace stability. Any mean that dropped values reports how many
it kept.

Two subsets of a cell's runs are used, and the difference matters:

* scored runs (`estimators.is_scored`) - everything about *outcomes*: pass
  rate, pass@k, check agreement, outcome consistency.
* generated runs (`_generated`) - everything about *behaviour*: length, format,
  tool traces, enums. The sets are not nested: a run whose judge failed has
  behaviour but no outcome, and a run that hit the token limit has an outcome
  (fail) but no behaviour.
"""

import sys
from collections import Counter, defaultdict
from math import isnan, nan
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.estimators import (
    K_VALUES,
    calculate_error_rate,
    calculate_truncation_rate,
    calculate_no_response_rate,
    calculate_pass_at_k,
    calculate_pass_hat_k,
    calculate_pass_rate,
    calculate_warn_rate,
    nanmean,
    pass_at_k_estimate,
    pass_at_k_support,
    pass_hat_k_estimate,
    scored,
    sd,
)
from metrics.judges import JudgeRubric, cell_judge_columns, config_judge_columns
from models import MeasuresSpec

# Identity and bookkeeping columns that are not measures.
_NOT_A_MEASURE = {"run_number"}


def _generated(runs: list[dict]) -> list[dict]:
    """Runs that produced a response"""
    return [
        run for run in runs
        if run.get("status") != "no_response" and run.get("response")
    ]


def _count_status(runs: list[dict], status: str) -> int:
    return sum(1 for run in runs if run.get("status") == status)

# Sentinel for "this evaluator did not emit this check on this run".
_ABSENT = object()


def _numeric_keys(runs: list[dict]) -> list[str]:
    """Measure keys that are numeric in every run of the cell.

    Discovered rather than listed so a new measure is aggregated automatically.
    Booleans are excluded: `passed` is an outcome, already carried by pass_rate.
    """
    if not runs:
        return []
    candidates = set(runs[0])
    for run in runs[1:]:
        candidates &= set(run)
    return sorted(
        key
        for key in candidates - _NOT_A_MEASURE
        if all(
            isinstance(run[key], (int, float)) and not isinstance(run[key], bool)
            for run in runs
        )
    )


# cross-run stability


def check_agreement(runs: list[dict]) -> float:
    """How consistently the cell's checks land the same way across runs.

    Each check is scored three-valued (True / False / absent) and gets the
    frequency of its modal value; the result is the mean over checks. 1.0 means
    every run produced identical check outcomes.
    """
    names = sorted({name for run in runs for name in (run.get("checks") or {})})
    if not names or not runs:
        return nan
    agreements = []
    for name in names:
        values = [(run.get("checks") or {}).get(name, _ABSENT) for run in runs]
        agreements.append(max(Counter(values).values()) / len(runs))
    return nanmean(agreements)


def field_presence_agreement(
    runs: list[dict], spec: MeasuresSpec, request_type: str | None = None
) -> float:
    """How consistently the same fields appear across the cell's runs.

    Per field, `2*max(p, 1-p) - 1` where p is the fraction of runs containing
    it: 1.0 when every run agrees, 0.0 when the runs split evenly. Normalised so
    0 (and not 0.5) is maximal instability, which keeps it comparable with the
    other stability measures.
    """
    resolved = spec.shape_for(request_type)
    if resolved is None:
        return nan
    _, shape = resolved
    fields = list(shape.fields) + list(shape.conditional)
    if not fields or not runs:
        return nan
    scores = []
    for field in fields:
        present = sum(
            1 for run in runs
            if field in (run.get("fields_present") or [])
            or field in (run.get("conditional_fields_present") or [])
        )
        p = present / len(runs)
        scores.append(2 * max(p, 1 - p) - 1)
    return nanmean(scores)


def _multiset_jaccard(a: list[str], b: list[str]) -> float:
    """Order-blind trace similarity that respects call counts.

    Counts matter: three `search_logs` calls versus one is drift even though
    the tool set is identical.
    """
    ca, cb = Counter(a), Counter(b)
    if not ca and not cb:
        return 1.0
    intersection = sum((ca & cb).values())
    union = sum((ca | cb).values())
    return intersection / union


def _normalized_lcs(a: list[str], b: list[str]) -> float:
    """Order-aware trace similarity: 2*|LCS| / (|a| + |b|)."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    previous = [0] * (len(b) + 1)
    for x in a:
        current = [0]
        for j, y in enumerate(b):
            current.append(
                previous[j] + 1 if x == y else max(current[j], previous[j + 1])
            )
        previous = current
    return 2 * previous[-1] / (len(a) + len(b))


def _pairwise_trace_stability(runs: list[dict], similarity) -> float:
    """Mean similarity over all run pairs, or NaN if there is nothing to compare."""
    sequences = [run.get("tool_sequence") or [] for run in runs]
    if len(sequences) < 2 or not any(sequences):
        # No tool use at all is not perfect stability - it is no measurement.
        return nan
    scores = [
        similarity(sequences[i], sequences[j])
        for i in range(len(sequences))
        for j in range(i + 1, len(sequences))
    ]
    return nanmean(scores)


# cell level (a cell is a version x case id)


def _outcome_consistency(runs: list[dict]) -> str:
    """Whether the cell's scored runs agree. `runs` must already be scored."""
    passed = [bool(run["passed"]) for run in runs]
    if not passed:
        return "no_verdict"
    if all(passed):
        return "all_pass"
    if not any(passed):
        return "all_fail"
    return "mixed"


def cell_metrics(
    runs: list[dict],
    spec: MeasuresSpec | None,
    semantic_stability: float = nan,
    code_stability: dict | None = None,
    rubric: JudgeRubric | None = None,
) -> dict:
    """Aggregate one (version, case_id) cell.

    `semantic_stability` and `code_stability` are passed in rather than computed
    here: one needs an embedding model, the other a Python parser, and every
    other measure in this module is pure arithmetic over the run records.
    Semantic stability is NaN when it was not computed for this cell; code
    stability contributes no columns at all when the experiment does not declare it.
    """
    first = runs[0]
    scored_runs = scored(runs)
    generated = _generated(runs)
    n = len(scored_runs)
    c = sum(1 for run in scored_runs if run["passed"])

    metrics = {
        "version": first["version"],
        "case_id": first["case_id"],
        "model": first["model"],
        "prompt": first["prompt"],
        "category": first.get("category"),
        "difficulty": first.get("difficulty"),
        # n is the pass metrics' denominator; n_runs is what was attempted.
        "n_runs": len(runs),
        "n": n,
        "n_no_response": _count_status(runs, "no_response"),
        "n_errors": _count_status(runs, "error"),
        "c": c,
        "pass_rate": c / n if n else nan,
        "no_response_rate": calculate_no_response_rate(runs),
        "error_rate": calculate_error_rate(runs),
        "warn_rate": calculate_warn_rate(runs),
        "truncation_rate": calculate_truncation_rate(runs),
        "outcome_consistency": _outcome_consistency(scored_runs),
        "check_agreement": check_agreement(scored_runs),
        "tool_trace_stability_jaccard": _pairwise_trace_stability(generated, _multiset_jaccard),
        "tool_trace_stability_lcs": _pairwise_trace_stability(generated, _normalized_lcs),
        "response_semantic_stability": semantic_stability,
    }

    if code_stability is not None:
        metrics.update(code_stability)

    if rubric is not None:
        metrics.update(cell_judge_columns(generated, rubric))

    for k in K_VALUES:
        metrics[f"pass_at_{k}"] = pass_at_k_estimate(n, c, k)
        metrics[f"pass_hat_{k}"] = pass_hat_k_estimate(n, c, k)

    for key in _numeric_keys(generated):
        values = [run[key] for run in generated]
        mean = nanmean(values)
        spread = sd(values)
        metrics[f"{key}_mean"] = mean
        metrics[f"{key}_sd"] = spread
        metrics[f"{key}_cv"] = spread / mean if mean else nan
        metrics[f"{key}_min"] = min(values)
        metrics[f"{key}_max"] = max(values)

    if spec is not None:
        metrics["field_presence_agreement"] = field_presence_agreement(
            generated, spec, first.get("request_type")
        )
        matches = [
            run["shape_match"] for run in generated if "shape_match" in run
        ]
        if matches:
            metrics["shape_match_rate"] = sum(matches) / len(matches)
        for field in spec.enums:
            values = [run.get(f"enum_{field}") for run in generated]
            counts = Counter(v for v in values if v is not None)
            metrics[f"enum_{field}_mode"] = counts.most_common(1)[0][0] if counts else None
            metrics[f"enum_{field}_distinct"] = len(counts)

    return metrics


def cell_table(
    records: list[dict],
    spec: MeasuresSpec | None,
    semantic_stability: dict[tuple[str, str], float] | None = None,
    code_stability: dict[tuple[str, str], dict] | None = None,
    rubric: JudgeRubric | None = None,
) -> list[dict]:
    """Both stability arguments map (version, case_id) to the cell's score.

    Cells `semantic_stability` does not mention are scored NaN (see
    `metrics.similarity`). `code_stability` left as None omits its columns
    entirely, which is how the non-code agents opt out.
    """
    stability = semantic_stability or {}
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for record in records:
        grouped[(record["version"], record["case_id"])].append(record)
    return [
        cell_metrics(
            runs,
            spec,
            stability.get(key, nan),
            None if code_stability is None else code_stability.get(key, {}),
            rubric,
        )
        for key, runs in sorted(grouped.items())
    ]


# config level


def _inventory(records: list[dict], list_key: str) -> dict:
    """Frequency of each name in a list-valued run field.

    Reports occurrences and the number of distinct cells affected: one case
    failing the same check five times and five cases failing it once are very
    different findings, and the raw count cannot tell them apart.
    """
    occurrences: Counter = Counter()
    cells_affected: dict[str, set] = defaultdict(set)
    for record in records:
        for name in record.get(list_key) or []:
            occurrences[name] += 1
            cells_affected[name].add((record["version"], record["case_id"]))
    return {
        name: {"count": count, "cells": len(cells_affected[name])}
        for name, count in occurrences.most_common()
    }


def config_metrics(
    records: list[dict], cells: list[dict], rubric: JudgeRubric | None = None
) -> dict:
    """Aggregate one version across all its cells."""
    first = records[0]
    metrics = {
        "version": first["version"],
        "model": first["model"],
        "prompt": first["prompt"],
        "n_runs": len(records),
        "n_scored": len(scored(records)),
        "n_no_response": _count_status(records, "no_response"),
        "n_errors": _count_status(records, "error"),
        "n_cells": len(cells),
        "pass_rate": calculate_pass_rate(records),
        "warn_rate": calculate_warn_rate(records),
        "no_response_rate": calculate_no_response_rate(records),
        "error_rate": calculate_error_rate(records),
    }

    for k in K_VALUES:
        supported, total = pass_at_k_support(records, k)
        metrics[f"pass_at_{k}"] = calculate_pass_at_k(records, k)
        metrics[f"pass_hat_{k}"] = calculate_pass_hat_k(records, k)
        metrics[f"pass_at_{k}_cells"] = supported
        if supported != total:
            metrics[f"pass_at_{k}_unsupported_cells"] = total - supported

    # Both gaps are taken at k = the design's runs per cell, not at a fixed k,
    # so they exist at n=3 and at n=5 alike
    sizes = Counter(record["case_id"] for record in records)
    gap_k = max(sizes.values())
    metrics["gap_k"] = gap_k
    metrics["flakiness_gap"] = calculate_pass_at_k(records, gap_k) - metrics["pass_at_1"]
    metrics["reliability_gap"] = metrics["pass_at_1"] - calculate_pass_hat_k(records, gap_k)

    consistency = Counter(cell["outcome_consistency"] for cell in cells)
    for label in ("all_pass", "all_fail", "mixed", "no_verdict"):
        metrics[f"cells_{label}"] = consistency.get(label, 0)

    # Stability measures average over cells, skipping cells where they are
    # undefined; report the surviving denominator alongside.
    for key in ("check_agreement", "tool_trace_stability_jaccard",
                "tool_trace_stability_lcs", "field_presence_agreement",
                "response_semantic_stability", "ast_equivalence_rate",
                "ast_shape_similarity"):
        values = [cell[key] for cell in cells if key in cell]
        measured = [v for v in values if not (isinstance(v, float) and isnan(v))]
        if not values:
            continue
        metrics[key] = nanmean(values)
        metrics[f"{key}_cells"] = len(measured)

    # Within-cell sd is run-to-run noise for a fixed task; between-cell sd is
    # how much the cases differ. Collapsing them into one number would hide
    # which of the two a configuration is actually varying in.
    for key in _numeric_keys(_generated(records)):
        cell_means = [cell[f"{key}_mean"] for cell in cells if f"{key}_mean" in cell]
        # Mean of cell means, not of runs
        metrics[f"{key}_mean"] = nanmean(cell_means)
        metrics[f"{key}_within_cell_sd"] = nanmean(
            [cell[f"{key}_sd"] for cell in cells if f"{key}_sd" in cell]
        )
        metrics[f"{key}_between_cell_sd"] = sd(cell_means)

    # Unscored runs still burned tokens, so cost covers every attempt.
    costs = [record["cost_usd"] for record in records if "cost_usd" in record]
    if costs and len(costs) == len(records):
        metrics["cost_usd_total"] = sum(costs)

    if rubric is not None:
        metrics.update(config_judge_columns(cells, rubric))

    return metrics


def config_table(
    records: list[dict], cells: list[dict], rubric: JudgeRubric | None = None
) -> list[dict]:
    by_version: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_version[record["version"]].append(record)
    cells_by_version: dict[str, list[dict]] = defaultdict(list)
    for cell in cells:
        cells_by_version[cell["version"]].append(cell)
    return [
        config_metrics(rows, cells_by_version[version], rubric)
        for version, rows in sorted(by_version.items())
    ]


# case level (the axis orthogonal to config: which tasks are hard)


def case_metrics(records: list[dict], cells: list[dict]) -> dict:
    """Aggregate one case across every version that ran it.

    Answers "which tasks are hard" rather than "which configuration is good".
    `cells_all_fail` is reported against `n_cells`
    """
    first = records[0]
    consistency = Counter(cell["outcome_consistency"] for cell in cells)
    metrics = {
        "case_id": first["case_id"],
        "category": first.get("category"),
        "difficulty": first.get("difficulty"),
        "n_runs": len(records),
        "n_scored": len(scored(records)),
        "n_versions": len({record["version"] for record in records}),
        "n_cells": len(cells),
        "pass_rate": calculate_pass_rate(records),
        "warn_rate": calculate_warn_rate(records),
        "no_response_rate": calculate_no_response_rate(records),
        "error_rate": calculate_error_rate(records),
        "pass_at_1": calculate_pass_at_k(records, 1),
        "cells_all_pass": consistency.get("all_pass", 0),
        "cells_all_fail": consistency.get("all_fail", 0),
        "cells_mixed": consistency.get("mixed", 0),
        "cells_no_verdict": consistency.get("no_verdict", 0),
    }
    verdict_cells = metrics["n_cells"] - metrics["cells_no_verdict"]
    metrics["fails_on_every_version"] = bool(
        verdict_cells and metrics["cells_all_fail"] == verdict_cells
    )
    top = Counter(
        name for record in records for name in (record.get("failed_check_names") or [])
    ).most_common(1)
    metrics["top_failed_check"] = top[0][0] if top else None
    return metrics


def case_table(records: list[dict], cells: list[dict]) -> list[dict]:
    by_case: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_case[record["case_id"]].append(record)
    cells_by_case: dict[str, list[dict]] = defaultdict(list)
    for cell in cells:
        cells_by_case[cell["case_id"]].append(cell)
    return [
        case_metrics(rows, cells_by_case[case_id])
        for case_id, rows in sorted(by_case.items())
    ]


# check and evaluator inventories (the oracle review queue)


def evaluator_stats(records: list[dict]) -> dict:
    """Pass/total per evaluator. An evaluator passes a run when all of its
    own checks pass, independent of the other evaluators' verdicts.
    Unscored runs are skipped.
    """
    stats: dict[str, dict] = defaultdict(lambda: {"total": 0, "passed": 0})
    for record in scored(records):
        for evaluator, checks in (record.get("evaluator_checks") or {}).items():
            stats[evaluator]["total"] += 1
            if all(checks.values()):
                stats[evaluator]["passed"] += 1
    return {
        name: {**s, "pass_rate": s["passed"] / s["total"] if s["total"] else 0.0}
        for name, s in sorted(stats.items())
    }


def _check_family(name: str) -> str:
    """The oracle family a check belongs to: the part before the first ':'."""
    return name.split(":", 1)[0]


def _inventory_entry(runs: int, failures: int, cells_ran: int, cells_failed: int) -> dict:
    return {
        "runs": runs,
        "failed": failures,
        "fail_rate": failures / runs if runs else nan,
        "cells_ran": cells_ran,
        "cells_failed": cells_failed,
        # A check that never passed anywhere it ran.
        "never_passed": bool(runs) and failures == runs,
    }


def check_inventory(records: list[dict]) -> dict:
    """Failure counts per check and per oracle family, with their denominators."""
    ran: Counter = Counter()
    failed: Counter = Counter()
    family_ran: Counter = Counter()
    family_failed: Counter = Counter()
    cells_ran: dict[str, set] = defaultdict(set)
    cells_failed: dict[str, set] = defaultdict(set)
    family_cells_ran: dict[str, set] = defaultdict(set)
    family_cells_failed: dict[str, set] = defaultdict(set)

    for record in records:
        cell = (record["version"], record["case_id"])
        for name, passed in (record.get("checks") or {}).items():
            family = _check_family(name)
            ran[name] += 1
            family_ran[family] += 1
            cells_ran[name].add(cell)
            family_cells_ran[family].add(cell)
            if not passed:
                failed[name] += 1
                family_failed[family] += 1
                cells_failed[name].add(cell)
                family_cells_failed[family].add(cell)

    return {
        "by_check": {
            name: _inventory_entry(
                ran[name], count, len(cells_ran[name]), len(cells_failed[name])
            )
            for name, count in failed.most_common()
        },
        "by_family": {
            family: _inventory_entry(
                family_ran[family],
                count,
                len(family_cells_ran[family]),
                len(family_cells_failed[family]),
            )
            for family, count in family_failed.most_common()
        },
    }


# nested breakdown


def _rate_by(records: list[dict], key: str) -> dict:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        value = record.get(key)
        if value is not None:
            grouped[value].append(record)
    return {
        value: {
            "n_runs": len(rows),
            "n_scored": len(scored(rows)),
            "pass_rate": calculate_pass_rate(rows),
            "warn_rate": calculate_warn_rate(rows),
            "no_response_rate": calculate_no_response_rate(rows),
            "error_rate": calculate_error_rate(rows),
        }
        for value, rows in sorted(grouped.items())
    }


def breakdowns(records: list[dict], spec: MeasuresSpec | None) -> dict:
    """Per-version nested views that do not fit a flat table."""
    by_version: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_version[record["version"]].append(record)

    out = {}
    for version, rows in sorted(by_version.items()):
        entry = {
            "by_evaluator": evaluator_stats(rows),
            "failed_checks": _inventory(rows, "failed_check_names"),
            "warnings": _inventory(rows, "warning_names"),
            "by_category": _rate_by(rows, "category"),
            "by_difficulty": _rate_by(rows, "difficulty"),
        }
        if spec is not None:
            entry["enum_distributions"] = {
                field: dict(
                    Counter(
                        row.get(f"enum_{field}") or "(missing)" for row in rows
                    ).most_common()
                )
                for field in spec.enums
            }
        out[version] = entry
    return out
