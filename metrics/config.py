import sys
from pathlib import Path

import yaml
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CONFIG_PATH = ROOT / "experiments" / "metrics.yaml"


class MetricsConfig(BaseModel):
    """One experiment's metrics inputs.

    `runs_per_cell` is the expected number of runs for every
    (version, case_id) cell. It is declared rather than inferred so a cell that
    lost runs is a hard error instead of a smaller denominator.

    `code_stability` turns on the AST measures, and is declared rather than
    inferred from the agent name so the metrics code carries no list of which
    agents write code.

    `reuse_verdicts_from` names another experiment whose verdicts are copied
    onto this one's identical executions (the shared anchor cells), so each
    output is judged once and both experiments carry the same verdict for it.
    """

    name: str
    agent: str
    raw: Path
    processed: Path
    runs_per_cell: int
    code_stability: bool = False
    reuse_verdicts_from: str | None = None


def load_metrics_config(
    experiment: str,
    config_path: Path | str | None = None,
) -> MetricsConfig:
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    experiments = data.get("experiments") or {}
    if experiment not in experiments:
        known = ", ".join(sorted(experiments)) or "(none)"
        raise ValueError(
            f"Experiment '{experiment}' not found in {path}. Known: {known}"
        )

    entry = dict(experiments[experiment])
    entry["name"] = experiment
    for key in ("raw", "processed"):
        # Paths are written repo-relative in the yaml; anchor them to the repo
        # root so the phase can be run from any working directory.
        entry[key] = (ROOT / entry[key]).resolve()
    return MetricsConfig(**entry)
