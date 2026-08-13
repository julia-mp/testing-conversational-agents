"""Pairwise phase: break MCQ ties between versions on a behavioral dimension.

Runs AFTER generate -> evaluate, over the same frozen (raw, processed) pair the
metrics phase reads. Finds the (case, dimension) cells where two versions landed
on the same MCQ rung and asks the pairwise judge which way the pair leans; output
feeds a Bradley-Terry fit per dimension.

Costs two API calls per comparison, so it prints its planned cost before spending.

    uv run python run_pairwise.py --experiment f1_prisma --dry-run
    uv run python run_pairwise.py --experiment f1_prisma
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.client import LiteLLMClient
from evaluators.judges import JUDGE_MAX_TOKENS, JUDGE_MODEL
from evaluators.judges.comparison import STRATEGIES, ComparisonJudge
from metrics.config import load_metrics_config
from metrics.dataset import load_run_records
from metrics.output import write_json, write_jsonl
from metrics.pairwise import build_pairs, run_comparisons, summarize

DEFAULT_OUT = ROOT / "storage" / "pairwise"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", required=True,
                       help="Experiment name declared in the metrics config")
    parser.add_argument("--config", default=None,
                       help="Metrics config yaml (default: experiments/metrics.yaml)")
    parser.add_argument("--out", default=None,
                       help=f"Output directory (default: {DEFAULT_OUT}/<experiment>)")
    parser.add_argument("--strategy", default="graded", choices=sorted(STRATEGIES),
                       help="Verdict formulation (default: graded)")
    parser.add_argument("--threshold", type=int, default=2,
                       help=(
                           "Combined two-ordering intensity needed to call drift "
                           "rather than 'same' (default: 2)"
                       ))
    parser.add_argument("--min-runs", type=int, default=1,
                       help="Skip a version whose cell has fewer answered runs than this")
    parser.add_argument("--max-pairs-per-cell", type=int, default=None,
                       help="Cap comparisons per (case, dimension, version pair)")
    parser.add_argument("--dry-run", action="store_true",
                       help="Plan the comparisons and print the cost without calling the judge")
    parser.add_argument("--allow-incomplete", action="store_true",
                       help="Warn instead of failing when runs are missing")
    return parser.parse_args()


def _print_plan(pairs: list[dict]) -> None:
    by_dimension: dict[str, int] = {}
    for pair in pairs:
        by_dimension[pair["dimension"]] = by_dimension.get(pair["dimension"], 0) + 1
    print(f"[pairwise] planned comparisons: {len(pairs)} ({2 * len(pairs)} judge calls)")
    for dimension, count in sorted(by_dimension.items()):
        print(f"[pairwise]   {dimension}: {count}")


def main() -> None:
    args = parse_args()
    config = load_metrics_config(args.experiment, args.config)

    print(f"[pairwise] experiment={config.name} agent={config.agent}")
    records = load_run_records(config, allow_incomplete=args.allow_incomplete)

    pairs = build_pairs(
        records,
        agent=config.agent,
        min_runs=args.min_runs,
        max_pairs_per_cell=args.max_pairs_per_cell,
    )
    _print_plan(pairs)

    if not pairs:
        print("[pairwise] nothing tied - no case/dimension had two versions on the "
              "same MCQ rung, so there is nothing for the pairwise judge to resolve")
        return

    if args.dry_run:
        print("[pairwise] dry run: no judge calls made")
        return

    judge = ComparisonJudge(
        client=LiteLLMClient(),
        model=JUDGE_MODEL,
        max_tokens=JUDGE_MAX_TOKENS,
        strategy=args.strategy,
        threshold=args.threshold,
    )
    print(f"[pairwise] judge={judge.model} strategy={judge.strategy_name} "
          f"threshold={judge.threshold}")

    def progress(index: int, total: int, row: dict) -> None:
        flag = ""
        if row["orderings_failed"]:
            flag = "  [judge call failed]"
        elif row["orderings_disagreed"]:
            flag = "  [orderings disagreed]"
        print(f"  [{index}/{total}] {row['case_id']}/{row['dimension']}  "
              f"{row['version_b']} vs {row['version_a']} -> {row['verdict']}{flag}")

    rows = run_comparisons(pairs, judge, on_progress=progress)
    stats = summarize(rows)

    out_dir = Path(args.out) if args.out else DEFAULT_OUT / config.name
    write_jsonl(out_dir / "comparisons.jsonl", rows)
    write_json(out_dir / "summary.json", stats)

    print(f"\n[pairwise] {stats['comparisons']} comparisons over "
          f"{stats['versions']} versions")
    for dimension, bucket in sorted(stats["per_dimension"].items()):
        print(f"[pairwise]   {dimension}: more={bucket['more']} same={bucket['same']} "
              f"less={bucket['less']} disagreed={bucket['disagreed']} "
              f"failed={bucket['failed']}")
    print(f"[pairwise] wrote -> {out_dir}")


if __name__ == "__main__":
    main()
