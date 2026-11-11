import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.registry import AGENTS
from models import (
    Case,
    AgentVersion,
    ExperimentConfig,
    ExecutionResult,
    EvaluationResult,
)
from evaluators import EVALUATORS
from evaluators.base import BaseEvaluator
from evaluators.judges.caller import JudgeCaller

from metrics.console import build_summary
from core.loaders import load_test_cases, load_prompt
from core.storage import get_output_path, save_results
from core import report

def select_cases(agent_name: str, case_ids: list[str] | None = None) -> list[Case]:
    """Load the agent's suite, narrowed to `case_ids` when that is set.

    Empty `case_ids` selects the whole suite. Unknown ids are a hard error
    rather than a silent no-op: a typo would otherwise shrink the run and skew
    every metric computed from it.
    """
    test_cases = load_test_cases(agent_name)
    if not case_ids:
        return test_cases

    by_id = {case.id: case for case in test_cases}
    unknown = [case_id for case_id in case_ids if case_id not in by_id]
    if unknown:
        raise ValueError(
            f"Unknown case ids for agent '{agent_name}': {', '.join(unknown)}"
        )
    return [by_id[case_id] for case_id in case_ids]

def run_generation_phase(
    config: ExperimentConfig,
    versions: list[AgentVersion],
    run_id: str,
) -> Path:
    agent_name = versions[0].agent
    agent = AGENTS[agent_name]
    if config.cells:
        by_id = {case.id: case for case in select_cases(
            agent_name, sorted({cell.case for cell in config.cells}))}
        cases_for = {v.name: [] for v in versions}
        for cell in config.cells:
            cases_for[cell.version].append((by_id[cell.case], cell.runs or config.runs_per_case))
    else:
        test_cases = select_cases(agent_name, config.cases)
        cases_for = {v.name: [(case, config.runs_per_case) for case in test_cases] for v in versions}

    for version in versions:
        system_prompt = load_prompt(version.agent, version.prompt)
        for test_case, runs in cases_for[version.name]:
            for run_number in range(runs):
                report.print_generation_progress(
                    case=test_case,
                    version=version,
                    run_number=run_number + 1,
                )
                result = agent.generate(
                    system_prompt=system_prompt,
                    version=version,
                    case=test_case,
                )
                execution = ExecutionResult(
                    experiment=config.name,
                    agent=version.agent,
                    version=version.name,
                    model=result.model,
                    prompt=version.prompt,
                    case_id=test_case.id,
                    run_number=run_number + 1,
                    input=test_case.input,
                    response=result.response,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    error=result.error,
                    error_kind=result.error_kind,
                    timestamp=datetime.now(),
                    tool_calls=result.tool_calls,
                    tool_steps_exhausted=result.tool_steps_exhausted,
                    max_tool_steps=result.max_tool_steps,
                    finish_reason=result.finish_reason,
                )
                save_results(config.name, execution, run_id)

    return get_output_path(config.name, run_id, processed=False)

def evaluate_execution(
    execution: ExecutionResult,
    test_case: Case,
    evaluators: list[BaseEvaluator] = EVALUATORS,
) -> EvaluationResult:
    """Apply the evaluators to one execution and fold their results into a
    single EvaluationResult. Pure: no IO, no printing, no global state — so the
    fail/warn/pass precedence below can be unit-tested in isolation."""
    merged_checks: dict[str, bool] = {}
    merged_warnings: list[str] = []
    evaluator_checks: dict[str, dict[str, bool]] = {}
    merged_judge_details: dict[str, Any] = {}
    evaluator_errors: list[str] = []
    for evaluator in evaluators:
        if evaluator.should_run(test_case):
            result = evaluator.evaluate(
                response=execution.response,
                test_case=test_case,
                tool_calls=execution.tool_calls,
            )
            merged_checks.update(result.checks)
            merged_warnings.extend(result.warnings)
            evaluator_checks[type(evaluator).__name__] = result.checks
            if result.error:
                evaluator_errors.append(f"{type(evaluator).__name__}: {result.error}")
            # Judges key their details by style, so several judges merge without
            # collision; deterministic evaluators contribute nothing here.
            merged_judge_details.update(result.judge_details)

    # Four-state precedence: a gating check failure is a functional regression
    # (fail); otherwise an evaluator that could not produce a verdict leaves the
    # run unscored (error); otherwise any warning is behavioral drift (warn);
    # otherwise pass. warn still counts as passed functionally.
    if not all(merged_checks.values()):
        status = "fail"
    elif evaluator_errors:
        status = "error"
    elif merged_warnings:
        status = "warn"
    else:
        status = "pass"

    return EvaluationResult(
        experiment=execution.experiment,
        case_id=execution.case_id,
        version=execution.version,
        model=execution.model,
        prompt=execution.prompt,
        run_number=execution.run_number,
        response=execution.response,
        status=status,
        passed=None if status == "error" else status != "fail",
        checks=merged_checks,
        warnings=merged_warnings,
        evaluator_checks=evaluator_checks,
        judge_details=merged_judge_details,
        error="; ".join(evaluator_errors) or None,
    )


#: Failed check recorded on a run that hit max_tokens before producing text.
TOKEN_LIMIT_CHECK = "within_token_limit"


def hit_token_limit(execution: ExecutionResult) -> bool:
    """True if generation produced no text because it ran out of max_tokens."""
    if execution.response:
        return False
    if execution.finish_reason == "length":
        return True
    return "finish_reason=length" in (execution.error or "")


def token_limit_result(execution: ExecutionResult) -> EvaluationResult:
    """Record a run that hit the token limit as a functional failure."""
    return EvaluationResult(
        experiment=execution.experiment,
        case_id=execution.case_id,
        version=execution.version,
        model=execution.model,
        prompt=execution.prompt,
        run_number=execution.run_number,
        response=execution.response,
        status="fail",
        passed=False,
        checks={TOKEN_LIMIT_CHECK: False},
        error="token limit exceeded",
    )


def no_response_result(execution: ExecutionResult) -> EvaluationResult:
    """Record an execution that never produced a response."""
    return EvaluationResult(
        experiment=execution.experiment,
        case_id=execution.case_id,
        version=execution.version,
        model=execution.model,
        prompt=execution.prompt,
        run_number=execution.run_number,
        response=execution.response,
        status="no_response",
        passed=None,
        checks={},
        error=execution.error or "generation produced no response",
    )

RunKey = tuple[str, str, int]


def _run_key(row: ExecutionResult | EvaluationResult) -> RunKey:
    return (row.version, row.case_id, row.run_number)


def _generation_fields(execution: ExecutionResult) -> dict:
    # `experiment` is a label, not part of what was generated: consolidation
    # keeps the label of the run that produced the row
    return execution.model_dump(exclude={"experiment"})


class VerdictDonor:
    """Verdicts of an already-scored experiment, offered to another one.

    The model and prompt experiments share their anchor cells: the same
    executions sit in both raw files. The judge samples at provider default, so
    scoring them twice would give the two experiments different verdicts on the
    same output. A donor verdict is copied only onto an execution identical to
    the donor's in every generated field, and only if it was scored.
    """

    def __init__(
        self,
        name: str,
        raw_path: Path,
        processed_path: Path,
        evaluators: list[BaseEvaluator],
    ) -> None:
        if not processed_path.exists():
            raise FileNotFoundError(
                f"Verdicts are reused from '{name}', which has not been scored "
                f"yet ({processed_path} is missing). Evaluate '{name}' first."
            )
        self.name = name
        with open(raw_path, "r", encoding="utf-8") as f:
            executions = [ExecutionResult.model_validate_json(l) for l in f if l.strip()]
        with open(processed_path, "r", encoding="utf-8") as f:
            verdicts = [EvaluationResult.model_validate_json(l) for l in f if l.strip()]
        self._generated = {_run_key(e): _generation_fields(e) for e in executions}
        self._verdicts = {_run_key(v): v for v in verdicts}
        self._check_judge_settings(evaluators)

    def _check_judge_settings(self, evaluators: list[BaseEvaluator]) -> None:
        """Refuse a donor scored by a different judge model or thinking level."""
        current = {
            (e.model, e.reasoning_effort) for e in evaluators if isinstance(e, JudgeCaller)
        }
        donor = {
            (details.get("judge_model"), details.get("reasoning_effort"))
            for verdict in self._verdicts.values()
            for details in verdict.judge_details.values()
            if isinstance(details, dict) and "judge_model" in details
        }
        mismatched = donor - current
        if mismatched:
            raise ValueError(
                f"'{self.name}' was judged with (model, thinking) {sorted(mismatched, key=str)}, "
                f"but this run judges with {sorted(current, key=str)}. "
                "Re-score the donor, or the two experiments would mix judge settings."
            )

    def verdict_for(self, execution: ExecutionResult, experiment_name: str) -> EvaluationResult | None:
        key = _run_key(execution)
        verdict = self._verdicts.get(key)
        if verdict is None or verdict.status == "error":
            return None
        if self._generated.get(key) != _generation_fields(execution):
            return None
        return verdict.model_copy(
            update={"experiment": experiment_name, "reused_from": self.name}
        )


def run_evaluation_phase(
    experiment_name: str,
    agent_name: str,
    raw_path: Path,
    run_id: str,
    case_ids: list[str] | None = None,
    overwrite_processed: bool = False,
    evaluators: list[BaseEvaluator] = EVALUATORS,
    donor: VerdictDonor | None = None,
) -> Path:
    evaluation_rows: list[dict] = []
    test_cases = select_cases(agent_name, case_ids)
    test_cases_by_id = {case.id: case for case in test_cases}

    processed_path = get_output_path(experiment_name, run_id, processed=True)

    if processed_path.exists() and overwrite_processed:
        processed_path.unlink()

    if processed_path.exists() and not overwrite_processed:
        raise FileExistsError(
            "Processed output already exists for this run_id. "
            "Use --overwrite-processed to regenerate."
        )

    evaluated_count = 0
    no_response_count = 0
    token_limit_count = 0
    skipped_invalid_case = 0
    reused_count = 0

    with open(raw_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            execution = ExecutionResult.model_validate_json(line)

            test_case = test_cases_by_id.get(execution.case_id)
            if test_case is None:
                skipped_invalid_case += 1
                continue

            if hit_token_limit(execution):
                evaluation_result = token_limit_result(execution)
                token_limit_count += 1
            elif execution.error or execution.response is None:
                evaluation_result = no_response_result(execution)
                no_response_count += 1
            elif donor and (reused := donor.verdict_for(execution, experiment_name)):
                evaluation_result = reused
                reused_count += 1
            else:
                evaluation_result = evaluate_execution(
                    execution, test_case, evaluators
                )
                evaluated_count += 1
            status = evaluation_result.status

            if status == "fail":
                report.print_evaluation_failure(
                    execution=execution,
                    checks=evaluation_result.checks,
                )
            elif status == "warn":
                report.print_evaluation_warning(
                    execution=execution,
                    warnings=evaluation_result.warnings,
                )
            elif status in ("error", "no_response"):
                report.print_unscored(
                    execution=execution,
                    status=status,
                    message=evaluation_result.error,
                )
            row = evaluation_result.model_dump()
            row["category"] = test_case.category
            row["difficulty"] = test_case.difficulty
            evaluation_rows.append(row)
            save_results(experiment_name, evaluation_result, run_id, processed=True)

    report.print_evaluation_counts(
        evaluated=evaluated_count,
        no_responses=no_response_count,
        token_limit=token_limit_count,
        skipped_invalid_case=skipped_invalid_case,
    )
    if donor:
        print(f"[evaluate] reused_from_{donor.name}={reused_count}")
    report.print_summary(build_summary(evaluation_rows))

    return processed_path
