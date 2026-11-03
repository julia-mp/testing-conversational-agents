"""Planned comparisons over the metrics phase's per-case tables."""

import argparse
import hashlib
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.comparisons import (
    DEFAULT_PLAN_PATH,
    ExperimentPlan,
    analyse_experiment,
    experiment_plans,
    load_cells,
    load_plan,
)
from metrics.output import write_csv, write_json

DEFAULT_METRICS_DIR = ROOT / "storage" / "metrics"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiment", default=None, help="Only this experiment (default: all planned)"
    )
    parser.add_argument(
        "--plan", default=None, help=f"Comparison plan yaml (default: {DEFAULT_PLAN_PATH})"
    )
    parser.add_argument(
        "--metrics-dir",
        default=None,
        help=f"Directory holding <experiment>/cells.csv (default: {DEFAULT_METRICS_DIR})",
    )
    return parser.parse_args(argv)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _select(plans: list[ExperimentPlan], experiment: str | None) -> list[ExperimentPlan]:
    if experiment is None:
        return plans
    selected = [plan for plan in plans if plan.experiment == experiment]
    if not selected:
        known = ", ".join(plan.experiment for plan in plans)
        raise ValueError(f"Experiment '{experiment}' is not planned. Known: {known}")
    return selected


def _print_summary(experiment: str, rows: list[dict], skipped: list[str]) -> None:
    print(f"\n[comparisons] {experiment}")
    for row in rows:
        mark = "*" if row["significant"] else " "
        effect = (
            f"median {row['median_percent_change']:+.1f}%"
            if row["scale"] == "log_ratio" and row["n_cases"]
            else f"median {row['median_difference']:+.3f}"
        )
        reachable = "" if row["could_reach_significance"] else "  (cannot reach significance)"
        print(
            f"{mark} {row['metric']:<40} {row['version_a']} -> {row['version_b']}: "
            f"{effect}, non-zero {row['n_nonzero']}/{row['n_cases']}, "
            f"p={row['p_value']:.4f}, Holm p={row['p_holm']:.4f}{reachable}"
        )
    if skipped:
        print(f"  skipped, no values: {', '.join(skipped)}")


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    plan_path = Path(args.plan) if args.plan else DEFAULT_PLAN_PATH
    metrics_dir = Path(args.metrics_dir) if args.metrics_dir else DEFAULT_METRICS_DIR
    plan = load_plan(plan_path)
    selected = _select(experiment_plans(plan), args.experiment)

    # Checked up front so a missing table fails before anything is written.
    missing = [
        str(metrics_dir / item.experiment / "cells.csv")
        for item in selected
        if not (metrics_dir / item.experiment / "cells.csv").exists()
    ]
    if missing:
        raise FileNotFoundError(
            "No metrics tables yet (make metrics EXPERIMENT=...): " + ", ".join(missing)
        )

    for item in selected:
        out_dir = metrics_dir / item.experiment
        cells_path = out_dir / "cells.csv"
        rows, skipped = analyse_experiment(
            item, load_cells(cells_path), plan.alpha, plan.log_metrics
        )
        write_csv(out_dir / "comparisons.csv", rows)
        write_json(
            out_dir / "comparisons_meta.json",
            {
                "experiment": item.experiment,
                "agent": item.agent,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "alpha": plan.alpha,
                "inputs": {
                    "cells": {"path": str(cells_path), "sha256": _sha256(cells_path)},
                    "plan": {"path": str(plan_path), "sha256": _sha256(plan_path)},
                },
                "skipped_metrics": skipped,
            },
        )
        _print_summary(item.experiment, rows, skipped)
        print(f"[comparisons] wrote -> {out_dir / 'comparisons.csv'}")


if __name__ == "__main__":
    main()
