import datetime
from pydantic import BaseModel

class EvaluatorResult(BaseModel):
    passed: bool
    checks: dict[str, bool]

class ExecutionResult(BaseModel):
    experiment: str
    agent: str
    version: str = ""
    model: str
    prompt: str
    case_id: str
    run_number: int
    input: str
    response: str
    input_tokens: int
    output_tokens: int
    error: str | None
    timestamp: datetime.datetime

class EvaluationResult(BaseModel):
    experiment: str
    case_id: str
    version: str = ""
    model: str
    prompt: str
    run_number: int
    response: str | None = None
    passed: bool
    checks: dict[str, bool]
    evaluator_checks: dict[str, dict[str, bool]] = {}
