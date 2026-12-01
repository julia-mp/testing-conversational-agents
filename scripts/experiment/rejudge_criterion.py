"""Re-ask one checkeval criterion on one case, keeping every other verdict.

Used when a criterion's text is reworded after the experiment was scored. A
full re-evaluation would re-draw every criterion of every judge; here only the
reworded criterion is asked, in a call of its own, and its verdict replaces
the stored one. The old verdict is kept on the detail entry under `previous`,
with the rejudge's own token usage, so the change stays auditable.

Experiments are processed in the order given. A row whose stored verdict was
copied from an experiment already processed in this call (`reused_from`)
receives that experiment's new verdict instead of a new judge call, so shared
anchor rows keep one verdict, as the verdict donor guarantees at scoring time.

    uv run python scripts/experiment/rejudge_criterion.py \\
        --case pr_004 --criterion probe_body_delivers_headline \\
        --tag "2026-11-11 reworded" model_prisma prompt_prisma [--dry-run]
"""

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.loaders import load_test_cases
from core.runner import _run_key, evaluate_execution
from evaluators import EVALUATORS, CheckEvalJudge
from metrics.config import load_metrics_config
from models import Case, EvaluationResult, ExecutionResult
from rescore_deterministic import SCORING_FIELDS, evaluators_for

_JUDGE = next(e for e in EVALUATORS if isinstance(e, CheckEvalJudge))


def single_criterion_case(case: Case, criterion_id: str) -> tuple[Case, bool]:
    """`case` with its checkeval rubric cut to one criterion, and whether it gates."""
    spec = case.llm_judges.checkeval
    for gating, group in ((True, spec.must), (False, spec.should)):
        for criterion in group:
            if criterion.id == criterion_id:
                only = spec.model_copy(
                    update={"must": [criterion] if gating else [], "should": [] if gating else [criterion]}
                )
                judges = case.llm_judges.model_copy(update={"checkeval": only})
                return case.model_copy(update={"llm_judges": judges}), gating
    raise ValueError(f"{case.id} does not ask {criterion_id}")


def ask(response: str, case: Case, criterion_id: str) -> dict:
    """One fresh verdict on `criterion_id`, as a checkeval detail entry."""
    result = _JUDGE.evaluate(response, case)
    if result.error:
        raise RuntimeError(f"judge call failed: {result.error}")
    details = result.judge_details["checkeval"]
    entry = next(c for c in details["criteria"] if c["id"] == criterion_id)
    usage = {k: v for k, v in details.items() if k != "criteria"}
    return {**entry, "rejudge_call": usage}


def merged(stored: EvaluationResult, criterion_id: str, new: dict, gating: bool, tag: str) -> EvaluationResult:
    """`stored` with its verdict on `criterion_id` replaced by `new`."""
    checkeval = dict(stored.judge_details["checkeval"])
    criteria = []
    for entry in checkeval["criteria"]:
        if entry["id"] == criterion_id:
            previous = {k: entry.get(k) for k in ("passed", "reason", "answered")}
            entry = {**new, "rejudged": tag, "previous": previous}
        criteria.append(entry)
    checkeval["criteria"] = criteria

    key = f"checkeval:{criterion_id}"
    evaluator_checks = {k: dict(v) for k, v in stored.evaluator_checks.items()}
    warnings = [w for w in stored.warnings if w != key]
    if gating:
        evaluator_checks["CheckEvalJudge"][key] = bool(new["passed"])
    elif not new["passed"]:
        warnings.append(key)
    return stored.model_copy(update={
        "judge_details": {**stored.judge_details, "checkeval": checkeval},
        "evaluator_checks": evaluator_checks,
        "warnings": warnings,
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("experiments", nargs="+")
    parser.add_argument("--case", required=True)
    parser.add_argument("--criterion", required=True)
    parser.add_argument("--tag", required=True, help="recorded on every rejudged entry")
    parser.add_argument("--dry-run", action="store_true", help="list the rows, call nothing")
    args = parser.parse_args()

    done: dict[str, dict] = {}  # experiment -> {run key: new verdict}
    for experiment in args.experiments:
        entry = load_metrics_config(experiment)
        case = next(c for c in load_test_cases(entry.agent) if c.id == args.case)
        asked_case, gating = single_criterion_case(case, args.criterion)
        with open(entry.raw, encoding="utf-8") as f:
            executions = {
                _run_key(e): e
                for e in (ExecutionResult.model_validate_json(l) for l in f if l.strip())
            }
        with open(entry.processed, encoding="utf-8") as f:
            rows = [EvaluationResult.model_validate_json(l) for l in f if l.strip()]

        verdicts: dict = {}
        out = []
        for row in rows:
            asked = row.case_id == args.case and any(
                c["id"] == args.criterion
                for c in row.judge_details.get("checkeval", {}).get("criteria", [])
            )
            if not asked:
                out.append(row)
                continue
            key = _run_key(row)
            if args.dry_run:
                action = f"copy from {row.reused_from}" if row.reused_from in done else "ask"
                print(f"  [{experiment}] would {action}: {row.version} r{row.run_number}")
                verdicts[key] = None
                out.append(row)
                continue
            if row.reused_from in done:
                new, source = done[row.reused_from][key], f"from {row.reused_from}"
            else:
                new, source = ask(row.response, asked_case, args.criterion), "asked"
            verdicts[key] = new
            updated = merged(row, args.criterion, new, gating, args.tag)
            fresh = evaluate_execution(executions[key], case, evaluators_for(updated))
            updated = updated.model_copy(update={f: getattr(fresh, f) for f in SCORING_FIELDS})
            old_passed = next(
                c["passed"] for c in row.judge_details["checkeval"]["criteria"] if c["id"] == args.criterion
            )
            print(f"  [{experiment}] {row.version} r{row.run_number}: {row.status} -> {updated.status} "
                  f"({args.criterion} {old_passed} -> {new['passed']}, {source})")
            out.append(updated)
        done[experiment] = verdicts

        if args.dry_run:
            continue
        backup = entry.processed.with_name(entry.processed.stem + f".before_rejudge_{args.case}.jsonl")
        if backup.exists():
            raise FileExistsError(f"{backup} exists; move it away before rejudging again")
        shutil.copy2(entry.processed, backup)
        with open(entry.processed, "w", encoding="utf-8") as f:
            for row in out:
                f.write(row.model_dump_json() + "\n")
        print(f"[{experiment}] rejudged {len(verdicts)} rows; wrote {entry.processed.name} (backup: {backup.name})")


if __name__ == "__main__":
    main()
