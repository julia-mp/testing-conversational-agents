"""Collapse every experiment's metrics output into one self-contained dashboard.

`run_metrics.py` writes one directory per experiment, each holding the same six
files. Comparing two configs therefore means opening two directories and diffing
CSV columns by eye. This script reads every one of those directories, embeds the
aggregate tables into a single HTML page, and writes it next to them.

Only the aggregate levels are embedded (config, cell, case, check inventory,
evaluator breakdown). `runs.jsonl` is deliberately left out: it carries the full
response text and would inflate the page by two orders of magnitude for data no
chart reads.

    uv run python scripts/build_dashboard.py
    uv run python scripts/build_dashboard.py --open
"""

import argparse
import csv
import json
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_METRICS_DIR = ROOT / "storage" / "metrics"
TEMPLATE = Path(__file__).resolve().parent / "dashboard_template.html"

# Categorical slots, in the order the palette validated them. Colour follows the
# model (the entity under test), never its rank in a sorted list, so filtering an
# experiment out never repaints the survivors.
SERIES_LIGHT = [
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100",
    "#e87ba4", "#008300", "#4a3aa7", "#e34948",
]
SERIES_DARK = [
    "#3987e5", "#d95926", "#199e70", "#c98500",
    "#d55181", "#008300", "#9085e9", "#e66767",
]

# Files an experiment directory must have to be worth reading.
REQUIRED = ("_meta.json", "configs.csv", "cells.csv", "cases.csv")

# The measures each tab plots, in display order. A measure absent from the data
# is skipped rather than drawn empty, so adding a measure upstream surfaces here
# with no change to this list beyond naming it.
FUNCTIONAL_MEASURES = [
    ("pass_rate", "Pass rate", "pct", "Runs passing every check"),
    ("pass_at_1", "pass@1", "pct", "Chen et al. estimator, k=1"),
    ("pass_at_3", "pass@3", "pct", "Chen et al. estimator, k=3"),
    ("pass_at_5", "pass@5", "pct", "Chen et al. estimator, k=5"),
]

DRIFT_MEASURES = [
    ("response_words_mean", "Response length", "num", "Words per response"),
    ("n_lines_mean", "Response structure", "num", "Lines per response"),
    ("field_coverage_mean", "Format adherence", "pct", "Required fields present"),
    ("n_unexpected_fields_mean", "Unexpected fields", "num", "Sections outside the spec"),
    ("n_tool_calls_mean", "Tool calls", "num", "Calls per run"),
    ("n_distinct_tools_mean", "Tool breadth", "num", "Distinct tools per run"),
    ("warn_rate", "Warning rate", "pct", "Runs raising a soft warning"),
]

STABILITY_MEASURES = [
    ("check_agreement", "Check agreement", "pct",
     "Modal-outcome frequency per check, across the cell's repeats"),
    ("field_presence_agreement", "Field presence agreement", "pct",
     "How consistently the same sections appear"),
    ("tool_trace_stability_jaccard", "Tool trace stability (Jaccard)", "pct",
     "Order-blind multiset overlap between repeated traces"),
    ("tool_trace_stability_lcs", "Tool trace stability (LCS)", "pct",
     "Order-sensitive overlap between repeated traces"),
    ("ast_equivalence_rate", "AST equivalence", "pct",
     "Repeated runs producing the identical normalized syntax tree"),
    ("ast_shape_similarity", "AST shape similarity", "pct",
     "Node-type trigram overlap between repeated runs"),
    ("flakiness_gap", "Flakiness gap", "pct",
     "pass@5 minus pass@1: how much a retry buys. Lower is more deterministic"),
    ("response_words_within_cell_sd", "Length instability", "num",
     "SD of response words within a cell (same case, repeated runs)"),
]

COST_MEASURES = [
    ("cost_usd_mean", "Cost per run", "usd", "Mean USD per run"),
    ("cost_usd_total", "Total cost", "usd", "USD across the whole config"),
    ("input_tokens_mean", "Input tokens", "num", "Mean per run"),
    ("output_tokens_mean", "Output tokens", "num", "Mean per run"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metrics-dir",
        default=None,
        help=f"Directory of per-experiment metrics output (default: {DEFAULT_METRICS_DIR})",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output html path (default: <metrics-dir>/dashboard.html)",
    )
    parser.add_argument(
        "--open", action="store_true", help="Open the dashboard in a browser when done"
    )
    return parser.parse_args()


def read_csv(path: Path) -> list[dict]:
    """Read a metrics CSV, coercing numeric columns and empty cells to None.

    The aggregate writer emits NaN as an empty cell ("not measurable here"), and
    that has to survive as null rather than becoming 0 - a cell that called no
    tools has no trace stability, which is not the same as zero stability.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for key, value in row.items():
            if value == "" or value == "nan":
                row[key] = None
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            row[key] = int(number) if number.is_integer() and "." not in value else number
    return rows


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def load_check_matrix(directory: Path) -> dict:
    """Per-config check and warning tallies, counted from the run table.

    `breakdowns.json` already carries failure and warning counts per config, but
    only the numerator: it says a check failed 18 times, not how many times it
    ran. The denominator cannot be recovered by dividing the suite-wide total by
    the config count either - checks are declared per case, so a check that only
    appears on three of nine cases does not run a uniform number of times per
    config. (Measured: 7 of prisma's 20 checks and 2 of ledgercore's 38 divide
    unevenly.) Only the run table has the answer, so read it here.

    Warnings are counted twice over, because one run can raise the same warning
    many times - `extra_tool_call:search_logs` fires once per extra call, and a
    single incident_investigator run has been seen raising 27 warnings. Dividing
    total occurrences by the run count therefore produces percentages above
    100%, which is not a rate at all. So both are kept: `occurrences` (how
    loudly) and `runs` (how widely, distinct runs with at least one). Only the
    second has the run count as a legitimate denominator.
    """
    runs_path = directory / "runs.jsonl"
    if not runs_path.exists():
        return {}

    matrix: dict[str, dict] = {}
    with runs_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            version = record.get("version")
            if not version:
                continue
            entry = matrix.setdefault(
                version, {"n_runs": 0, "case_runs": {}, "checks": {}, "warnings": {}}
            )
            entry["n_runs"] += 1
            case_id = record.get("case_id")
            entry["case_runs"][case_id] = entry["case_runs"].get(case_id, 0) + 1

            for name, outcome in (record.get("checks") or {}).items():
                stat = entry["checks"].setdefault(
                    name, {"runs": 0, "failed": 0, "cases": {}}
                )
                stat["runs"] += 1
                per_case = stat["cases"].setdefault(case_id, {"runs": 0, "failed": 0})
                per_case["runs"] += 1
                if outcome is False:
                    stat["failed"] += 1
                    per_case["failed"] += 1

            for name in set(record.get("warning_names") or []):
                stat = entry["warnings"].setdefault(
                    name, {"occurrences": 0, "runs": 0, "cases": {}}
                )
                stat["runs"] += 1
                per_case = stat["cases"].setdefault(case_id, {"runs": 0, "occurrences": 0})
                per_case["runs"] += 1
            for name in record.get("warning_names") or []:
                entry["warnings"][name]["occurrences"] += 1
                entry["warnings"][name]["cases"][case_id]["occurrences"] += 1

    # Flatten the per-case maps into lists ranked by how much each case
    # contributed, so the page can name the cases a signal came from rather than
    # only counting them. Cases that never triggered the signal are dropped -
    # they are the bulk of the map and say nothing.
    for entry in matrix.values():
        for name, stat in entry["checks"].items():
            failing = sorted(
                (
                    {"case": case_id, "failed": counts["failed"], "runs": counts["runs"]}
                    for case_id, counts in stat["cases"].items()
                    if counts["failed"]
                ),
                key=lambda item: (-item["failed"], item["case"]),
            )
            entry["checks"][name] = {
                "runs": stat["runs"],
                "failed": stat["failed"],
                "cases": len(stat["cases"]),
                "failed_cases": len(failing),
                "case_detail": failing,
                "fail_rate": stat["failed"] / stat["runs"] if stat["runs"] else None,
            }
        for name, stat in entry["warnings"].items():
            raising = sorted(
                (
                    {
                        "case": case_id,
                        "occurrences": counts["occurrences"],
                        "runs": counts["runs"],
                    }
                    for case_id, counts in stat["cases"].items()
                    if counts["occurrences"]
                ),
                key=lambda item: (-item["occurrences"], item["case"]),
            )
            entry["warnings"][name] = {
                "occurrences": stat["occurrences"],
                "runs": stat["runs"],
                "cases": len(raising),
                "case_detail": raising,
                # Share of runs touched at least once - bounded, unlike occurrences.
                "run_rate": stat["runs"] / entry["n_runs"] if entry["n_runs"] else None,
                # Mean occurrences per run: how loud, not how wide.
                "per_run": stat["occurrences"] / entry["n_runs"] if entry["n_runs"] else None,
            }
    return matrix


def load_experiment(directory: Path) -> dict | None:
    missing = [name for name in REQUIRED if not (directory / name).exists()]
    if missing:
        print(f"[dashboard][skip] {directory.name}: missing {', '.join(missing)}")
        return None

    meta = read_json(directory / "_meta.json")
    configs = read_csv(directory / "configs.csv")
    cells = read_csv(directory / "cells.csv")
    cases = read_csv(directory / "cases.csv")
    checks = read_json(directory / "checks.json").get("by_check", {})
    breakdowns = read_json(directory / "breakdowns.json")

    return {
        "name": meta.get("experiment", directory.name),
        "dir": directory.name,
        "agent": meta.get("agent", "unknown"),
        "generated_at": meta.get("generated_at"),
        "runs_per_cell": meta.get("runs_per_cell"),
        "counts": meta.get("counts", {}),
        "configs": configs,
        "cells": cells,
        "cases": cases,
        "checks": checks,
        "breakdowns": breakdowns,
        "matrix": load_check_matrix(directory),
    }


def assign_model_colors(experiments: list[dict]) -> dict:
    """Map each model to a fixed categorical slot.

    Sorted by model name rather than by appearance order or pass rate, so the
    mapping is stable across rebuilds and a model keeps its hue when an
    experiment is added, removed, or filtered out in the UI.
    """
    models = sorted({row["model"] for exp in experiments for row in exp["configs"]})
    if len(models) > len(SERIES_LIGHT):
        print(
            f"[dashboard][warn] {len(models)} models exceeds the {len(SERIES_LIGHT)}-slot "
            "categorical ceiling; the tail will reuse slots. Fold models into families "
            "or facet before reading colour as identity."
        )
    return {
        model: {
            "slot": index % len(SERIES_LIGHT),
            "light": SERIES_LIGHT[index % len(SERIES_LIGHT)],
            "dark": SERIES_DARK[index % len(SERIES_DARK)],
        }
        for index, model in enumerate(models)
    }


def present_measures(catalog: list[tuple], experiments: list[dict]) -> list[dict]:
    """Keep only the measures at least one config actually reports."""
    available = {
        key
        for exp in experiments
        for row in exp["configs"]
        for key, value in row.items()
        if value is not None
    }
    return [
        {"key": key, "label": label, "format": fmt, "help": helptext}
        for key, label, fmt, helptext in catalog
        if key in available
    ]


def flag_duplicates(experiments: list[dict]) -> list[dict]:
    """Note experiment directories whose config-level numbers are identical.

    Re-running the metrics phase into a new directory (an `_v2` suffix) leaves
    two directories describing the same generation set. They are both shown -
    dropping one silently would hide a real re-run - but the page says so.
    """
    signatures: dict[str, list[str]] = {}
    for exp in experiments:
        signature = json.dumps(
            sorted(
                (row["version"], row.get("pass_rate"), row.get("n_runs"))
                for row in exp["configs"]
            ),
            sort_keys=True,
        )
        signatures.setdefault(signature, []).append(exp["dir"])

    for group in signatures.values():
        if len(group) > 1:
            for exp in experiments:
                if exp["dir"] in group:
                    exp["duplicate_of"] = [name for name in group if name != exp["dir"]]
    return experiments


def build_payload(metrics_dir: Path) -> dict:
    directories = sorted(path for path in metrics_dir.iterdir() if path.is_dir())
    experiments = [exp for exp in (load_experiment(d) for d in directories) if exp]
    if not experiments:
        raise SystemExit(f"[dashboard] no experiment directories found in {metrics_dir}")

    # Newest first: the run someone just finished is the one they want to see.
    experiments.sort(key=lambda exp: (exp["generated_at"] or "", exp["dir"]), reverse=True)
    flag_duplicates(experiments)

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": str(metrics_dir),
        "models": assign_model_colors(experiments),
        "measures": {
            "functional": present_measures(FUNCTIONAL_MEASURES, experiments),
            "drift": present_measures(DRIFT_MEASURES, experiments),
            "stability": present_measures(STABILITY_MEASURES, experiments),
            "cost": present_measures(COST_MEASURES, experiments),
        },
        "experiments": experiments,
    }


def main() -> None:
    args = parse_args()
    metrics_dir = Path(args.metrics_dir) if args.metrics_dir else DEFAULT_METRICS_DIR
    out_path = Path(args.out) if args.out else metrics_dir / "dashboard.html"

    payload = build_payload(metrics_dir)
    template = TEMPLATE.read_text(encoding="utf-8")

    # `</script>` inside the payload would close the host tag early; escaping the
    # slash keeps the JSON valid while making the sequence inert to the parser.
    blob = json.dumps(payload, allow_nan=False).replace("</", "<\\/")
    html = template.replace("__DASHBOARD_DATA__", blob)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")

    runs = sum(exp["counts"].get("runs", 0) for exp in payload["experiments"])
    configs = sum(len(exp["configs"]) for exp in payload["experiments"])
    print(
        f"[dashboard] {len(payload['experiments'])} experiments · {configs} configs · "
        f"{runs} runs · {len(payload['models'])} models"
    )
    print(f"[dashboard] wrote -> {out_path} ({out_path.stat().st_size / 1024:.0f} KB)")

    if args.open:
        webbrowser.open(out_path.resolve().as_uri())


if __name__ == "__main__":
    main()
