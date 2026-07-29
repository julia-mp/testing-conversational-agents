import sys
import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import ExperimentConfig, AgentVersion, Case, MeasuresSpec

MODELS_PATH = ROOT / "experiments" / "models.yaml"

def load_experiment_config(config_path: str) -> ExperimentConfig:
    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return ExperimentConfig(**data)

def load_agent_version(name: str) -> AgentVersion:
    models = _load_models_registry()
    for agent_dir in (ROOT / "agents").iterdir():
        if not agent_dir.is_dir():
            continue
        versions_file = agent_dir / "versions.yaml"
        if not versions_file.exists():
            continue
        data = yaml.safe_load(versions_file.read_text(encoding="utf-8"))
        for entry in data.get("versions", []):
            if entry["name"] == name:
                model_tag = entry["model"]
                if model_tag not in models:
                    raise ValueError(f"Model tag '{model_tag}' not found in models.yaml")
                entry["model"] = models[model_tag]["model"]
                entry["agent"] = agent_dir.name
                return AgentVersion(**entry)
    raise ValueError(f"Version '{name}' not found in any agent versions.yaml")

def load_test_cases(agent_name: str) -> list[Case]:
    directory = ROOT / "agents" / agent_name / "cases"
    cases = []
    for path in sorted(directory.glob("*.yaml")):
        with open(path, "r", encoding="utf-8") as f:
            cases.append(Case(agent=agent_name, **yaml.safe_load(f)))
    return cases

def load_measures_spec(agent_name: str) -> MeasuresSpec | None:
    """Load an agent's response-shape measures spec, or None if it has none."""
    path = ROOT / "agents" / agent_name / "measures.yaml"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return MeasuresSpec(**(yaml.safe_load(f) or {}))

def load_prompt(agent_name: str, prompt_name: str) -> str:
    path = ROOT / "agents" / agent_name / "prompts" / f"{prompt_name}.yaml"
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["system_prompt"]

def _load_models_registry() -> dict:
    with open(MODELS_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["models"]
