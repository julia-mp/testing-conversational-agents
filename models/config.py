from pydantic import BaseModel


class GenerationConfig(BaseModel):
    temperature: float = 0.2
    max_tokens: int = 500


class AgentVersion(BaseModel):
    name: str
    agent: str
    model: str
    prompt: str
    generation: GenerationConfig = GenerationConfig()


class ExperimentConfig(BaseModel):
    name: str
    versions: list[str]
    test_suite: list[str]
    runs_per_case: int
