import datetime
from pydantic import BaseModel

class ExecutionResult(BaseModel):
    experiment: str
    agent: str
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
