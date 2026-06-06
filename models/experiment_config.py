from pydantic import BaseModel


class ExperimentConfig(BaseModel):
    name: str
    versions: list[str]
    test_suite: list[str]
    runs_per_case: int
