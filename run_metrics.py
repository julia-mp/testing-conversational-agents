"""Metrics phase: generate -> evaluate -> metrics.

Reads a frozen generation set and its evaluation, joins them, derives per-run
measures, and aggregates to cell and config level. Computes nothing that costs
an API call, so it is cheap to re-run as the metric definitions evolve.

    uv run python run_metrics.py --experiment f1_ledgercore
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import report
from core.loaders import load_measures_spec
from metrics.aggregate import (
    breakdowns,
    case_table,
    cell_table,
    check_inventory,
    config_table,
)
from metrics.config import load_metrics_config
from metrics.dataset import load_run_records
from metrics.measures import add_measures
from metrics.output import build_meta, write_csv, write_json, write_jsonl
from metrics.pricing import load_pricing

DEFAULT_OUT = ROOT / "storage" / "metrics"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiment",
        required=True,
        help="Experiment name declared in the metrics config",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Metrics config yaml (default: experiments/metrics.yaml)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help=f"Output directory (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help=(
            "Warn instead of failing when runs are missing (unjoined rows, "
            "short or absent cells). Inconsistent runs - a stale evaluation, an "
            "unknown case id - still fail."
        ),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = load_metrics_config(args.experiment, args.config)
    spec = load_measures_spec(config.agent)

    print(f"[metrics] experiment={config.name} agent={config.agent}")
    print(f"[metrics] raw={config.raw}")
    print(f"[metrics] processed={config.processed}")
    print(f"[metrics] measures_spec={'yes' if spec else 'none'}")

    pricing = load_pricing()
    records = add_measures(
        load_run_records(config, allow_incomplete=args.allow_incomplete), spec, pricing
    )

    unpriced = pricing.unpriced({record["model"] for record in records})
    if unpriced:
        print(
            f"[metrics][warn] no price for {len(unpriced)} model(s); cost omitted "
            f"for them (add to experiments/pricing.yaml): {', '.join(unpriced)}"
        )

    cells = cell_table(records, spec)
    configs = config_table(records, cells)
    cases = case_table(records, cells)

    checks = check_inventory(records)

    out_dir = Path(args.out) if args.out else DEFAULT_OUT / config.name
    write_jsonl(out_dir / "runs.jsonl", records)
    write_csv(out_dir / "cells.csv", cells)
    write_csv(out_dir / "configs.csv", configs)
    write_csv(out_dir / "cases.csv", cases)
    write_json(out_dir / "breakdowns.json", breakdowns(records, spec))
    write_json(out_dir / "checks.json", checks)
    write_json(
        out_dir / "_meta.json",
        build_meta(config, len(records), len(cells), len(configs), ROOT),
    )

    report.print_metrics_summary(
        configs,
        cases,
        checks,
        experiment=config.name,
        agent=config.agent,
        runs_per_cell=config.runs_per_cell,
    )
    print(f"\n[metrics] wrote -> {out_dir}")


if __name__ == "__main__":
    main()
