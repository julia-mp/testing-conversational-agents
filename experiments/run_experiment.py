import json
import sys
import yaml
from datetime import datetime
from pathlib import Path

# import from project root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.base_agent import BaseAgent
from models import (
    ExperimentConfig,
    ExecutionResult,
    TestCase,
    AgentResponse,
    EvaluationResult,
)
from evaluation.functional.deterministic_checks import run_deterministic_checks

# loaders

def load_experiment_config(
    config_path: str,
) -> ExperimentConfig:

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return ExperimentConfig(**data)


def load_test_cases(
    agent_name: str,
) -> list[TestCase]:

    path = (
        Path("test_cases")
        / agent_name
        / "functional.json"
    )

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return [
        TestCase(**case)
        for case in data
    ]

def load_prompt(
    agent_name: str,
    prompt_name: str,
) -> str:

    path = (
        Path("agents")
        / agent_name
        / "prompts"
        / f"{prompt_name}.txt"
    )

    with open(path, "r", encoding="utf-8") as f:
        return f.read()

# storage

def save_results(
    experiment_name: str,
    results: ExecutionResult | EvaluationResult,
    run_id: str,
    processed: bool = False,
):

    output_dir = Path("storage/processed") if processed else Path("storage/raw")
    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )
    output_path = (
        output_dir
        / f"{experiment_name}_{run_id}.jsonl"
    )
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(
            results.model_dump_json()
        )
        f.write("\n")

# main runner

def main():

    config_path = (
        "experiments/configs/pilot/"
        "code_prompt_comparison.yaml"
    )

    config = load_experiment_config(
        config_path
    )
    run_id = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    print(
        f"run_id={run_id}"
    )

    test_cases = load_test_cases(
        config.agent
    )

    agent = BaseAgent()

    for model in config.models:
        for prompt_name in config.prompts:
            system_prompt = load_prompt(
                config.agent,
                prompt_name,
            )
            for test_case in test_cases:
                for run_number in range(
                    config.runs_per_case
                ):
                    print(
                        f"[{test_case.id}] "
                        f"model={model} "
                        f"prompt={prompt_name} "
                        f"run={run_number + 1}"
                    )
                    raw_result = agent.generate(
                        system_prompt=system_prompt,
                        user_message=test_case.input,
                        model=model,
                        temperature=config.generation.temperature,
                        max_tokens=config.generation.max_tokens,
                    )
                    result = AgentResponse.model_validate(raw_result)
                    # print(result)
                    execution = ExecutionResult(
                        experiment=config.name,
                        agent=config.agent,
                        model=result.model,
                        prompt=prompt_name,
                        case_id=test_case.id,
                        run_number=run_number + 1,
                        input=test_case.input,
                        response=result.response,
                        input_tokens=result.input_tokens,
                        output_tokens=result.output_tokens,
                        error=result.error,
                        timestamp=datetime.now(),
                    )
                    save_results(
                        config.name,
                        execution,
                        run_id,
                    )
                    if not result.error:
                        evaluation = run_deterministic_checks(
                            response=result.response,
                            checks=test_case.checks,
                        )
                        evaluation_result = EvaluationResult(
                            experiment=config.name,
                            case_id=test_case.id,
                            model=result.model,
                            prompt=prompt_name,
                            run_number=run_number + 1,
                            passed=evaluation["passed"],
                            checks=evaluation["checks"],
                        )
                        save_results(
                            config.name,
                            evaluation_result,
                            run_id,
                            processed=True,
                        )

if __name__ == "__main__":
    main()
