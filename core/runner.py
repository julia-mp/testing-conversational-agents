import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.base_agent import BaseAgent
from models import ExperimentConfig, ExecutionResult, AgentResponse, EvaluationResult
from models.agent_version import AgentVersion
from evaluation.functional.base import BaseEvaluator
from evaluation.functional.checks_evaluator import ChecksEvaluator
from evaluation.functional.code_evaluator import CodeEvaluator
from evaluation.functional.structural_evaluator import StructuralEvaluator
from evaluation.functional.format_evaluator import FormatEvaluator
from experiments.evaluation_summary import EvaluationSummary
from experiments.loaders import load_test_cases, load_prompt
from experiments.storage import get_output_path, save_results

EVALUATOR_SETS: dict[str, list[BaseEvaluator]] = {
    "code_generator": [
        ChecksEvaluator(),
        CodeEvaluator(),
        StructuralEvaluator(),
        FormatEvaluator(),
    ],
    "ledgercore": [
        ChecksEvaluator(),
        CodeEvaluator(),
        StructuralEvaluator(),
        FormatEvaluator(),
    ],
}

def _truncate_text(text: str, max_chars: int = 800) -> str:
    stripped = text.strip()
    if len(stripped) <= max_chars:
        return stripped
    return stripped[:max_chars] + "\n... [truncated]"

def _print_evaluation_failure(
    execution: ExecutionResult,
    checks: dict[str, bool],
) -> None:
    failed_checks = [name for name, passed in checks.items() if not passed]
    print(
        f"[fail] case_id={execution.case_id} "
        f"run={execution.run_number} "
        f"version={execution.version} "
        f"model={execution.model} "
        f"prompt={execution.prompt}"
    )
    print("[fail] failed_checks=" + ", ".join(failed_checks))
    # print("[fail] output:")
    # print(_truncate_text(execution.response))

def run_generation_phase(
    config: ExperimentConfig,
    versions: list[AgentVersion],
    run_id: str,
) -> Path:
    agent_name = versions[0].agent
    test_cases = load_test_cases(agent_name)
    agent = BaseAgent()

    for version in versions:
        system_prompt = load_prompt(version.agent, version.prompt)
        for test_case in test_cases:
            for run_number in range(config.runs_per_case):
                print(
                    f"[generate][{test_case.id}] "
                    f"version={version.name} "
                    f"model={version.model} "
                    f"prompt={version.prompt} "
                    f"run={run_number + 1}"
                )
                raw_result = agent.generate(
                    system_prompt=system_prompt,
                    user_message=test_case.input,
                    model=version.model,
                    temperature=version.generation.temperature,
                    max_tokens=version.generation.max_tokens,
                )
                result = AgentResponse.model_validate(raw_result)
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
                )
                save_results(config.name, execution, run_id)

    return get_output_path(config.name, run_id, processed=False)

def run_evaluation_phase(
    config: ExperimentConfig,
    versions: list[AgentVersion],
    raw_path: Path,
    run_id: str,
    overwrite_processed: bool = False,
) -> Path:
    summary = EvaluationSummary()
    agent_name = versions[0].agent
    test_cases = load_test_cases(agent_name)
    test_cases_by_id = {case.id: case for case in test_cases}
    evaluators = EVALUATOR_SETS[agent_name]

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

            if execution.error:
                skipped_with_error += 1
                continue

            test_case = test_cases_by_id.get(execution.case_id)
            if test_case is None:
                skipped_invalid_case += 1
                continue

            merged_checks: dict[str, bool] = {}
            evaluator_checks: dict[str, dict[str, bool]] = {}
            for evaluator in evaluators:
                if evaluator.should_run(test_case):
                    result = evaluator.evaluate(
                        response=execution.response,
                        test_case=test_case,
                    )
                    merged_checks.update(result.checks)
                    evaluator_checks[type(evaluator).__name__] = result.checks

            evaluation_result = EvaluationResult(
                experiment=config.name,
                case_id=execution.case_id,
                version=execution.version,
                model=execution.model,
                prompt=execution.prompt,
                run_number=execution.run_number,
                response=execution.response,
                passed=all(merged_checks.values()),
                checks=merged_checks,
                evaluator_checks=evaluator_checks,
            )
            if not evaluation_result.passed:
                _print_evaluation_failure(
                    execution=execution,
                    checks=evaluation_result.checks,
                )
            summary.add(
                version=execution.version,
                model=execution.model,
                prompt=execution.prompt,
                case_id=execution.case_id,
                passed=evaluation_result.passed,
                evaluator_checks=evaluation_result.evaluator_checks,
                category=test_case.category,
                difficulty=test_case.difficulty,
            )
            save_results(config.name, evaluation_result, run_id, processed=True)
            evaluated_count += 1

    print(
        f"[evaluate] evaluated={evaluated_count} "
        f"skipped_with_error={skipped_with_error} "
        f"skipped_invalid_case={skipped_invalid_case}"
    )
    summary.print_report()

    return processed_path
