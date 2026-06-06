import sys
import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import ExperimentConfig, Case

def load_experiment_config(config_path: str) -> ExperimentConfig:
    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return ExperimentConfig(**data)

def load_test_cases(agent_name: str) -> list[Case]:
    directory = Path("test_cases") / agent_name
    cases = []
    for path in sorted(directory.glob("*.yaml")):
        with open(path, "r", encoding="utf-8") as f:
            cases.append(Case(**yaml.safe_load(f)))
    return cases

def load_prompt(agent_name: str, prompt_name: str) -> str:
    path = Path("agents") / agent_name / "prompts" / f"{prompt_name}.txt"
    with open(path, "r", encoding="utf-8") as f:
        return f.read()
