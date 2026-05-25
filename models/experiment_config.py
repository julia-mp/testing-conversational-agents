from pydantic import BaseModel

class GenerationConfig(BaseModel):
    temperature: float = 0.2
    max_tokens: int = 500

class ExperimentConfig(BaseModel):
    name: str
    agent: str
    models: list[str]
    prompts: list[str]
    test_suite: list[str]
    runs_per_case: int
    generation: GenerationConfig
