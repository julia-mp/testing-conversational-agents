from pydantic import BaseModel


class GenerationConfig(BaseModel):
    """Per-version generation settings.

    `temperature` defaults to None, meaning "don't send the parameter" — every
    model then samples at its own provider default. That is the controlled
    setting for the experiments: several current models (Opus 4.7+, Sonnet 5+,
    GPT-5.5+, o-series) removed the sampling parameters outright and 400 on any
    value, so a temperature can only be applied to a subset of the model grid.
    Setting it on some configs and not others would make sampling covary with
    model family. Set it explicitly only for a temperature-sweep experiment,
    and scope that to models that accept one.
    """
    temperature: float | None = None
    max_tokens: int = 500


class AgentVersion(BaseModel):
    name: str
    agent: str
    model: str
    prompt: str
    generation: GenerationConfig = GenerationConfig()


class ExperimentConfig(BaseModel):
    """One experiment: a set of versions run over a set of cases.

    `cases` selects a subset of the agent's suite by case id; omit it (or leave
    it empty) to run every case the agent has. The pilot uses it to hold the
    un-piloted remainder of each suite back as the held-out split for prompt
    design.
    """
    name: str
    versions: list[str]
    test_suite: list[str]
    runs_per_case: int
    cases: list[str] = []
