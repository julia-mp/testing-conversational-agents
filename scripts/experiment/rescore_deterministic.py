"""Re-run the deterministic evaluators on a scored experiment, keeping its judge verdicts.

Used after an evaluator bug fix. A full re-evaluation would call the judges
again, and the judge samples at provider default, so it would re-draw every
verdict; here each judge's contribution (checks, warnings, error, details) is
read back from the stored processed row instead, and only the deterministic
evaluators run. No API call is made.

The processed file is rewritten in place, in its original row order, after a
backup copy is written next to it (`<name>.before_rescore.jsonl`). `--check`
writes nothing: it rescores and reports the rows whose verdict would change,
which on an unchanged codebase must be none.

    uv run python scripts/experiment/rescore_deterministic.py model_prisma --check
    uv run python scripts/experiment/rescore_deterministic.py model_prisma
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_test_cases
from core.runner import _run_key, evaluate_execution, hit_token_limit
from evaluators import EVALUATORS
from evaluators.base import BaseEvaluator
from evaluators.judges.base import LLMJudgeBase
from metrics.config import load_metrics_config
from models import Case, EvaluationResult, EvaluatorResult, ExecutionResult, ToolCall

#: Fields a rescore may change; everything else is copied from the stored row.
SCORING_FIELDS = ("status", "passed", "checks", "warnings", "evaluator_checks", "error")


class StoredJudge(BaseEvaluator):
    """Stands in for a judge by replaying the verdict stored on one row."""

    def __init__(self, judge: LLMJudgeBase, stored: EvaluationResult) -> None:
        self.name = type(judge).__name__
        self.style = str(judge.style)
        self.stored = stored

    def should_run(self, test_case: Case) -> bool:
        # The judge ran on this row iff it left an entry, even an empty one
        return self.name in self.stored.evaluator_checks

    def evaluate(
        self, response: str, test_case: Case, tool_calls: list[ToolCall] | None = None
    ) -> EvaluatorResult:
        checks = self.stored.evaluator_checks[self.name]
        # Judge warnings are named `<style>:<criterion>` or `no_deliverable:<style>`
        warnings = [
            w for w in self.stored.warnings
            if w.startswith(f"{self.style}:") or w == f"no_deliverable:{self.style}"
        ]
        # evaluate_execution joins evaluator errors as "<Name>: <message>; ..."
        prefix = f"{self.name}: "
        errors = [
            part[len(prefix):]
            for part in (self.stored.error or "").split("; ")
            if part.startswith(prefix)
        ]
        details = {
            k: v for k, v in self.stored.judge_details.items() if k == self.style
        }
        return EvaluatorResult(
            passed=all(checks.values()),
            checks=checks,
            warnings=warnings,
            error="; ".join(errors) or None,
            judge_details=details,
        )


def evaluators_for(stored: EvaluationResult) -> list[BaseEvaluator]:
    """EVALUATORS in their usual order, each judge replaced by its stored verdict."""
    return [
        _stand_in(e, stored) if isinstance(e, LLMJudgeBase) else e for e in EVALUATORS
    ]


def _stand_in(judge: LLMJudgeBase, stored: EvaluationResult) -> StoredJudge:
    # evaluate_execution keys evaluator_checks by class name, so the stand-in
    # must carry the judge's
    cls = type(type(judge).__name__, (StoredJudge,), {})
    return cls(judge, stored)


def rescore(experiment: str) -> tuple[list[EvaluationResult], list[EvaluationResult]]:
    """Return (stored rows, rescored rows), aligned and in file order."""
    entry = load_metrics_config(experiment)
    cases = {case.id: case for case in load_test_cases(entry.agent)}
    with open(entry.raw, encoding="utf-8") as f:
        executions = {
            _run_key(e): e
            for e in (ExecutionResult.model_validate_json(l) for l in f if l.strip())
        }
    with open(entry.processed, encoding="utf-8") as f:
        stored_rows = [EvaluationResult.model_validate_json(l) for l in f if l.strip()]

    rescored = []
    for stored in stored_rows:
        execution = executions[_run_key(stored)]
        if hit_token_limit(execution) or execution.error or execution.response is None:
            # Never reached the evaluators; nothing to rescore
            rescored.append(stored)
            continue
        fresh = evaluate_execution(execution, cases[stored.case_id], evaluators_for(stored))
        rescored.append(
            stored.model_copy(update={f: getattr(fresh, f) for f in SCORING_FIELDS})
        )
    return stored_rows, rescored


def describe(old: EvaluationResult, new: EvaluationResult) -> str:
    flipped = sorted(
        k for k in old.checks.keys() | new.checks.keys()
        if old.checks.get(k) != new.checks.get(k)
    )
    warn_diff = sorted(set(old.warnings) ^ set(new.warnings))
    return (
        f"{old.version} {old.case_id} r{old.run_number}: {old.status} -> {new.status}"
        + (f" | checks {flipped}" if flipped else "")
        + (f" | warnings {warn_diff}" if warn_diff else "")
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("experiments", nargs="+", help="names from experiments/metrics.yaml")
    parser.add_argument("--check", action="store_true", help="report changes, write nothing")
    args = parser.parse_args()

    for experiment in args.experiments:
        stored_rows, rescored = rescore(experiment)
        changed = [
            (o, n) for o, n in zip(stored_rows, rescored)
            if o.model_dump(include=set(SCORING_FIELDS)) != n.model_dump(include=set(SCORING_FIELDS))
        ]
        print(f"[{experiment}] rows={len(stored_rows)} changed={len(changed)}")
        for old, new in changed:
            print("  " + describe(old, new))

        if args.check or not changed:
            continue
        processed = load_metrics_config(experiment).processed
        backup = processed.with_name(processed.stem + ".before_rescore.jsonl")
        if backup.exists():
            raise FileExistsError(f"{backup} exists; move it away before rescoring again")
        shutil.copy2(processed, backup)
        with open(processed, "w", encoding="utf-8") as f:
            for row in rescored:
                f.write(row.model_dump_json() + "\n")
        print(f"  wrote {processed} (backup: {backup.name})")


if __name__ == "__main__":
    main()
