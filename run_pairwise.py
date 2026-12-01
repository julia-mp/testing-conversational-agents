"""Pairwise phase: one prompt version against baseline, per a pre-registered question.

Runs AFTER generate -> evaluate, over the same frozen (raw, processed) pair the
metrics phase reads. Exploratory: the pairwise judge has no human calibration.

Two stages, both resumable (rows already written are kept, failed ones retried):
1. padding (questions with `padding: true` only): the judge model writes a
   step-by-step paraphrase of each padding response's code -> padding.jsonl.
   Read it before stage 2: a paraphrase that adds information breaks the
   length control.
2. compare: every pair, both orderings -> comparisons.jsonl + summary.json.

    uv run python run_pairwise.py --question ledgercore_informativeness --stage padding
    uv run python run_pairwise.py --question ledgercore_informativeness --stage compare
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.client import LiteLLMClient
from core.loaders import load_test_cases
from evaluators.judges import JUDGE_MODEL, JUDGE_REASONING_EFFORT
from evaluators.judges.pairwise import PairwiseJudge
from metrics.config import load_metrics_config
from metrics.dataset import load_run_records
from metrics.output import append_jsonl, read_jsonl, write_json, write_jsonl
from metrics.pairwise import (build_pairs, load_questions, pair_key, padding_key,
                              padding_targets, summarize)
from metrics.pairwise_forms import FORMS

DEFAULT_OUT = ROOT / "storage" / "pairwise"

MAX_TOKENS = 4000


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--question", required=True, choices=sorted(load_questions()))
    parser.add_argument("--stage", required=True, choices=("padding", "compare"))
    parser.add_argument("--out", default=None,
                        help=f"Output directory (default: {DEFAULT_OUT}/<question>)")
    return parser.parse_args()


def _judge(max_tokens: int = MAX_TOKENS) -> PairwiseJudge:
    return PairwiseJudge(client=LiteLLMClient(), model=JUDGE_MODEL,
                         max_tokens=max_tokens, reasoning_effort=JUDGE_REASONING_EFFORT)


def _load(question):
    config = load_metrics_config(question.experiment)
    if config.agent != question.agent:
        sys.exit(f"[pairwise] {question.id} is declared for {question.agent}, "
                 f"but {config.name} runs {config.agent}")
    print(f"[pairwise] question={question.id} experiment={config.name} agent={config.agent}")
    records = load_run_records(config)
    cases_by_id = {case.id: case for case in load_test_cases(config.agent)}
    return records, cases_by_id


def stage_padding(question, records, out_dir: Path) -> None:
    if not question.padding:
        sys.exit(f"[pairwise] {question.id} has no padding control; run --stage compare")
    path = out_dir / "padding.jsonl"
    done = {tuple(r["key"]) for r in read_jsonl(path) if r.get("paraphrase")}
    # failed rows are retried: keep only the good ones on disk
    write_jsonl(path, [r for r in read_jsonl(path) if r.get("paraphrase")])
    judge = _judge()
    targets = [r for v in question.versions for r in padding_targets(records, question, v)]
    targets = list({padding_key(r): r for r in targets}.values())
    todo = [r for r in targets if padding_key(r) not in done]
    print(f"[pairwise] padding: {len(todo)} to write ({len(targets) - len(todo)} on disk)")
    failed = 0
    for index, record in enumerate(todo, 1):
        text, error, details = judge.paraphrase(FORMS[question.form].padding_source(record))
        failed += text is None
        append_jsonl(path, {
            "key": list(padding_key(record)),
            "paraphrase": text,
            "error": error,
            "judge_model": judge.model,
            "reasoning_effort": judge.reasoning_effort,
            **details,
        })
        print(f"  [{index}/{len(todo)}] {record['model']} {record['case_id']} "
              f"run {record['run_number']}" + (f"  [failed: {error}]" if error else ""))
    print(f"[pairwise] padding written -> {path} ({failed} failed; rerun to retry)")


def stage_compare(question, records, cases_by_id, out_dir: Path) -> None:
    padding = {tuple(r["key"]): r["paraphrase"]
               for r in read_jsonl(out_dir / "padding.jsonl") if r.get("paraphrase")}
    pairs = []
    for version in question.versions:
        targets = padding_targets(records, question, version)
        missing = [padding_key(r) for r in targets if padding_key(r) not in padding]
        if missing:
            sys.exit(f"[pairwise] {len(missing)} padding paraphrases missing for {version}; "
                     "run --stage padding first")
        pairs += build_pairs(records, question, version, cases_by_id, padding)

    path = out_dir / "comparisons.jsonl"
    kept = {pair_key(r): r for r in read_jsonl(path) if r["outcome"] != "failed"}
    write_jsonl(path, list(kept.values()))
    todo = [p for p in pairs if pair_key(p) not in kept]
    print(f"[pairwise] compare: {len(todo)} pairs to run ({len(kept)} on disk), "
          f"{2 * len(todo)} judge calls")

    judge = _judge()
    for index, pair in enumerate(todo, 1):
        result = judge.compare(pair["_context"], question.text,
                               pair["_shown_a"], pair["_shown_b"])
        row = {k: v for k, v in pair.items() if not k.startswith("_")}
        row.update({
            "outcome": result.outcome,
            "answers": result.answers,
            "reasonings": result.reasonings,
            "errors": result.errors,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "judge_model": judge.model,
            "reasoning_effort": judge.reasoning_effort,
        })
        append_jsonl(path, row)
        kept[pair_key(row)] = row
        print(f"  [{index}/{len(todo)}] {row['kind']:7s} {row['model']} {row['case_id']} "
              f"runs {row['run_a']}/{row['run_b']} -> {row['outcome']}")

    rows = [kept[pair_key(p)] for p in pairs if pair_key(p) in kept]
    write_jsonl(path, rows)
    stats = summarize(rows, question)
    write_json(out_dir / "summary.json", stats)
    for version, by_model in stats.items():
        print(f"\n[pairwise] version={version}" + (
            f" main_interpretable={by_model['main_interpretable']}"
            if "main_interpretable" in by_model else " (no padding control)"))
        for model, kinds in by_model.items():
            if not isinstance(kinds, dict) or model == "padding_pooled":
                continue
            main = kinds.get("main") or {}
            for kind, e in (("main", main), ("matched", main.get("length_matched")),
                            ("clean", main.get("clean")), ("null", kinds.get("null")),
                            ("padding", kinds.get("padding"))):
                if e:
                    print(f"[pairwise]   {model:16s} {kind:7s} n={e['pairs']:3d} "
                          f"b={e['b_wins']} a={e['a_wins']} both={e['both']} "
                          f"neither={e['neither']} inconsistent={e['inconsistent']} "
                          f"failed={e['failed']} net_b={e['net_b']:+.3f}")
    print(f"[pairwise] wrote -> {out_dir}")


def main() -> None:
    args = parse_args()
    question = load_questions()[args.question]
    out_dir = Path(args.out) if args.out else DEFAULT_OUT / question.id
    records, cases_by_id = _load(question)
    if args.stage == "padding":
        stage_padding(question, records, out_dir)
    else:
        stage_compare(question, records, cases_by_id, out_dir)


if __name__ == "__main__":
    main()
