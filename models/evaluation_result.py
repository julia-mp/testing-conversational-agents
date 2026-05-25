from pydantic import BaseModel

class EvaluationResult(BaseModel):
    experiment: str
    case_id: str
    model: str
    prompt: str
    run_number: int
    passed: bool
    checks: dict[str, bool]
