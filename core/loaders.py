import sys
import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import (
    AgentVersion,
    Case,
    ExperimentConfig,
    JudgeCatalog,
    MeasuresSpec,
    PairwiseQuestion,
)

MODELS_PATH = ROOT / "experiments" / "models.yaml"

def load_experiment_config(config_path: str) -> ExperimentConfig:
    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return ExperimentConfig(**data)

def expand_versions(spec: dict, agent: str, grids: dict) -> list[dict]:
    """Expand a versions.yaml cross-product spec into concrete version entries.

    A version is fully determined by its prompt and its model, so the spec
    declares those two axes and the name is derived as
    ``{prefix}_{prompt}_{model_tag.lower()}``. Entries carry the models.yaml
    *tag* in ``model``; load_agent_version resolves it to the litellm string.

    A prompt is either a bare string (runs over the spec-level model grid) or a
    mapping with its own ``models``, for prompts that are deliberately not run
    over the full grid.
    """
    prefix = spec["prefix"]
    generation = spec.get("generation", {})
    entries: list[dict] = []
    seen: set[str] = set()
    for prompt in spec.get("prompts", []):
        if isinstance(prompt, str):
            prompt_name, models = prompt, spec["models"]
        else:
            prompt_name, models = prompt["name"], prompt.get("models", spec["models"])
        for tag in _resolve_models(models, grids):
            name = f"{prefix}_{prompt_name}_{tag.lower()}"
            if name in seen:
                raise ValueError(f"Duplicate version name '{name}' in {agent}/versions.yaml")
            seen.add(name)
            entries.append({
                "agent": agent,
                "name": name,
                "prompt": prompt_name,
                "model": tag,
                # Copied per entry: load_agent_version mutates what it returns.
                "generation": dict(generation),
            })
    return entries


def expand_agent_versions(agent_name: str) -> list[dict]:
    """Every version one agent declares, as raw dicts holding models.yaml tags."""
    path = ROOT / "agents" / agent_name / "versions.yaml"
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    return expand_versions(spec, agent_name, _load_grids())


def list_agent_versions() -> list[dict]:
    """Every version every agent declares, ordered by agent then name."""
    entries = []
    for agent_dir in sorted((ROOT / "agents").iterdir()):
        if (agent_dir / "versions.yaml").exists():
            entries.extend(expand_agent_versions(agent_dir.name))
    return entries


def load_agent_version(name: str) -> AgentVersion:
    models = _load_models_registry()
    for entry in list_agent_versions():
        if entry["name"] == name:
            model_tag = entry["model"]
            if model_tag not in models:
                raise ValueError(f"Model tag '{model_tag}' not found in models.yaml")
            entry["model"] = models[model_tag]["model"]
            entry["extra_body"] = models[model_tag].get("extra_body")
            return AgentVersion(**entry)
    raise ValueError(f"Version '{name}' not found in any agent versions.yaml")


def _resolve_models(models: str | list, grids: dict) -> list[str]:
    """A model list is either a named grid from models.yaml or an inline list."""
    if isinstance(models, str):
        if models not in grids:
            raise ValueError(f"Model grid '{models}' not found in models.yaml")
        return grids[models]
    return models

def load_test_cases(agent_name: str) -> list[Case]:
    """The agent's suite, with every named judge criterion resolved."""
    directory = ROOT / "agents" / agent_name / "cases"
    catalog = load_judge_catalog(agent_name)
    cases = []
    for path in sorted(directory.glob("*.yaml")):
        with open(path, "r", encoding="utf-8") as f:
            case = Case(agent=agent_name, **yaml.safe_load(f))
        if case.llm_judges is not None:
            try:
                resolved = case.llm_judges.resolved(catalog)
            except ValueError as e:
                raise ValueError(f"{case.id}: {e}") from e
            case = case.model_copy(update={"llm_judges": resolved})
        cases.append(case)
    return cases

def load_judge_catalog(agent_name: str) -> JudgeCatalog | None:
    """Load the criteria an agent's cases can name, or None if it has none."""
    path = ROOT / "agents" / agent_name / "judges.yaml"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return JudgeCatalog(**(yaml.safe_load(f) or {}))

def load_measures_spec(agent_name: str) -> MeasuresSpec | None:
    """Load an agent's response-shape measures spec, or None if it has none."""
    path = ROOT / "agents" / agent_name / "measures.yaml"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return MeasuresSpec(**(yaml.safe_load(f) or {}))

def load_pairwise_questions(agent_name: str) -> list[PairwiseQuestion]:
    """Load an agent's pre-registered pairwise questions, or [] if it has none."""
    path = ROOT / "agents" / agent_name / "pairwise.yaml"
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    unknown = set(data) - {"questions"}
    if unknown:
        raise ValueError(f"{path}: unknown top-level keys {sorted(unknown)}")
    return [PairwiseQuestion(agent=agent_name, **entry) for entry in data.get("questions") or []]

def load_prompt(agent_name: str, prompt_name: str) -> str:
    path = ROOT / "agents" / agent_name / "prompts" / f"{prompt_name}.yaml"
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["system_prompt"]

def _load_models_registry() -> dict:
    with open(MODELS_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["models"]

def _load_grids() -> dict:
    with open(MODELS_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f).get("grids", {})
