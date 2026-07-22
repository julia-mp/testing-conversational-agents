import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.registry import AGENTS
from models import Case, AgentVersion, ExperimentConfig, ExecutionResult, EvaluationResult
from evaluators import EVALUATORS
from evaluators.base import BaseEvaluator

from metrics.functional_metrics import build_summary
from core.loaders import load_test_cases, load_prompt
from core.storage import get_output_path, save_results
from core import report

def select_cases(config: ExperimentConfig, agent_name: str) -> list[Case]:
    """Load the agent's suite, narrowed to `config.cases` when that is set.

    An empty `cases` runs the whole suite. Unknown ids are a hard error rather
    than a silent no-op: a typo would otherwise shrink the run and skew every
    metric computed from it.
    """
    test_cases = load_test_cases(agent_name)
    if not config.cases:
        return test_cases

    by_id = {case.id: case for case in test_cases}
    unknown = [case_id for case_id in config.cases if case_id not in by_id]
    if unknown:
        raise ValueError(
            f"Unknown case ids for agent '{agent_name}': {', '.join(unknown)}"
        )
    return [by_id[case_id] for case_id in config.cases]

def run_generation_phase(
    config: ExperimentConfig,
    versions: list[AgentVersion],
    run_id: str,
) -> Path:
    agent_name = versions[0].agent
    test_cases = select_cases(config, agent_name)
    agent = AGENTS[agent_name]

    for version in versions:
        system_prompt = load_prompt(version.agent, version.prompt)
        for test_case in test_cases:
            for run_number in range(config.runs_per_case):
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
                    timestamp=datetime.now(),
                    tool_calls=result.tool_calls,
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
            # Judges key their details by style, so several judges merge without
            # collision; deterministic evaluators contribute nothing here.
            merged_judge_details.update(result.judge_details)

    # Tri-state precedence: a gating check failure is a functional
    # regression (fail); otherwise any warning is behavioral drift
    # (warn); otherwise pass. warn still counts as passed functionally.
    if not all(merged_checks.values()):
        status = "fail"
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
        passed=status != "fail",
        checks=merged_checks,
        warnings=merged_warnings,
        evaluator_checks=evaluator_checks,
        judge_details=merged_judge_details,
    )

def run_evaluation_phase(
    config: ExperimentConfig,
    versions: list[AgentVersion],
    raw_path: Path,
    run_id: str,
    overwrite_processed: bool = False,
    evaluators: list[BaseEvaluator] = EVALUATORS,
) -> Path:
    evaluation_rows: list[dict] = []
    agent_name = versions[0].agent
    test_cases = select_cases(config, agent_name)
    test_cases_by_id = {case.id: case for case in test_cases}

    processed_path = get_output_path(config.name, run_id, processed=True)

    if processed_path.exists() and overwrite_processed:
        processed_path.unlink()

    if processed_path.exists() and not overwrite_processed:
        raise FileExistsError(
            "Processed output already exists for this run_id. "
            "Use --overwrite-processed to regenerate."
        )

    evaluated_count = 0
    skipped_with_error = 0
    skipped_invalid_case = 0

    with open(raw_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            execution = ExecutionResult.model_validate_json(line)

            # response=None guards raw files written before the client learned
            # to flag empty completions as errors
            if execution.error or execution.response is None:
                skipped_with_error += 1
                continue

            test_case = test_cases_by_id.get(execution.case_id)
            if test_case is None:
                skipped_invalid_case += 1
                continue

            evaluation_result = evaluate_execution(
                execution, test_case, evaluators
            )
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
            row = evaluation_result.model_dump()
            row["category"] = test_case.category
            row["difficulty"] = test_case.difficulty
            evaluation_rows.append(row)
            save_results(config.name, evaluation_result, run_id, processed=True)
            evaluated_count += 1

    report.print_evaluation_counts(
        evaluated=evaluated_count,
        skipped_with_error=skipped_with_error,
        skipped_invalid_case=skipped_invalid_case,
    )
    report.print_summary(build_summary(evaluation_rows))

    return processed_path
