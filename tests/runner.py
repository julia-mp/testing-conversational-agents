import json
import os
import sys
import time
import yaml
from datetime import datetime

# imports from the project root
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agents.base_agent import BaseAgent
from agents.prompts import PROMPT_VERSIONS

RESULTS_DIR = os.path.join(ROOT, "results")

# load config file
def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    # support both `model` (single) and `models` (list)
    if "model" in config and "models" not in config:
        config["models"] = [config.pop("model")]
    elif "models" in config:
        config.pop("model", None)
    else:
        raise ValueError("Config must define either 'model' or 'models'.")

    return config

def resolve_cases_file(config: dict) -> str:
    """Resolve cases_file relative to the project root"""
    cases_file = config["cases_file"]
    if not os.path.isabs(cases_file):
        cases_file = os.path.join(ROOT, cases_file)
    if not os.path.exists(cases_file):
        raise FileNotFoundError(f"Cases file not found: {cases_file}")
    return cases_file

def load_cases(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def resolve_prompt_versions(config: dict) -> dict:
    requested = config.get("prompt_versions")
    if not requested:
        return PROMPT_VERSIONS  # run all if not specified

    missing = [k for k in requested if k not in PROMPT_VERSIONS]
    if missing:
        raise ValueError(
            f"Prompt version(s) not found in prompts.py: {missing}\n"
            f"Available: {list(PROMPT_VERSIONS.keys())}"
        )
    return {k: PROMPT_VERSIONS[k] for k in requested}

# output results (includes timestamp in filename)

def save_results(results: dict, experiment_id: str) -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{experiment_id}_{timestamp}.json"
    filepath = os.path.join(RESULTS_DIR, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    return filepath

# main execution

def run_experiments(config_path: str):
    config = load_config(config_path)
    cases_file = resolve_cases_file(config)
    cases = load_cases(cases_file)
    prompt_versions = resolve_prompt_versions(config)

    experiment_id = config["experiment_id"]
    models = config["models"]
    repetitions = config["repetitions"]
    temperature = config.get("temperature", 0.7)
    max_tokens = config.get("max_tokens", 1024)

    total_calls = len(models) * len(prompt_versions) * len(cases) * repetitions

    print(f"\n{'='*60}")
    print(f"  {experiment_id}")
    if config.get("description"):
        print(f"  {config['description']}")
    print(f"  Models:      {models}")
    print(f"  Versions:    {list(prompt_versions.keys())}")
    print(f"  Cases:       {len(cases)}")
    print(f"  Repetitions: {repetitions}")
    print(f"  Total calls: {total_calls}")
    print(f"{'='*60}\n")

    run_data = {
        "metadata": {
            "experiment_id": experiment_id,
            "description": config.get("description"),
            "config_file": os.path.relpath(config_path, ROOT),
            "timestamp": datetime.now().isoformat(),
            "models": models,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "repetitions": repetitions,
            "prompt_versions": list(prompt_versions.keys()),
            "cases_file": os.path.relpath(cases_file, ROOT),
        },
        "results": [],
    }

    agent = BaseAgent()
    call_count = 0

    for model in models:
        for prompt_version, system_prompt in prompt_versions.items():
            print(f"── model={model} | prompt={prompt_version}")

            for case in cases:
                for rep in range(1, repetitions + 1):
                    call_count += 1
                    print(
                        f"   [{call_count}/{total_calls}] "
                        f"case={case['id']} | rep={rep}/{repetitions}",
                        end=" ... ",
                        flush=True,
                    )

                    result = agent.generate(
                        system_prompt=system_prompt,
                        user_message=case["user_message"],
                        model=model,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )

                    run_data["results"].append({
                        # ids and metadata
                        "case_id": case["id"],
                        "category": case["category"],
                        "model": result["model"],
                        "prompt_version": prompt_version,
                        "repetition": rep,
                        # input
                        "system_prompt": system_prompt,
                        "user_message": case["user_message"],
                        "reference_response": case.get("reference_response"),
                        "validation_criteria": case.get("validation_criteria"),
                        # output
                        "response": result["response"],
                        "input_tokens": result["input_tokens"],
                        "output_tokens": result["output_tokens"],
                        "error": result["error"],
                    })

                    print("ERROR" if result["error"] else "ok")
                    time.sleep(0.5)  # stay within rate limits

            print()

    output_path = save_results(run_data, experiment_id)
    print(f"✓ Done. Results saved to:\n  {output_path}")
    print(f"  Total records: {len(run_data['results'])}\n")
    return output_path

# TODO: maybe load all experiments and choose the one to run in an interactive menu instead of via command line arg?
if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python tests/runner.py <path/to/experiment.yaml>")
        sys.exit(1)

    run_experiments(sys.argv[1])
