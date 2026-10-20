from pydantic import BaseModel, model_validator


class GenerationConfig(BaseModel):
    """Per-version generation settings.

    `temperature` defaults to None, meaning "don't send the parameter", every
    model then samples at its own provider default.
    """
    temperature: float | None = None
    max_tokens: int = 500


class AgentVersion(BaseModel):
    name: str
    agent: str
    model: str
    prompt: str
    generation: GenerationConfig = GenerationConfig()
    # Provider routing from models.yaml (e.g. OpenRouter provider pinning).
    # Part of the model's definition, not a generation setting.
    extra_body: dict | None = None


class Cell(BaseModel):
    version: str
    case: str
    runs: int | None = None


class ExperimentConfig(BaseModel):
    """One experiment: a set of versions run over a set of cases.

    `cases` selects a subset of the agent's suite by case id; omit it (or leave
    it empty) to run every case the agent has. The pilot uses it to hold the
    un-piloted remainder of each suite back as the held-out split for prompt
    design.

    `cells` replaces the versions x cases cross-product with an explicit list
    of (version, case) pairs, for runs that generate a drawn sample.
    """
    name: str
    versions: list[str]
    runs_per_case: int
    cases: list[str] = []
    cells: list[Cell] = []

    @model_validator(mode="after")
    def _cells_within_declared_versions(self) -> "ExperimentConfig":
        if self.cells and self.cases:
            raise ValueError("Set either `cases` or `cells`, not both.")
        unknown = sorted({c.version for c in self.cells} - set(self.versions))
        if unknown:
            raise ValueError(f"Cells name versions not in `versions`: {', '.join(unknown)}")
        return self
