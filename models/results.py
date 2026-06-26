import datetime
from typing import Literal
from pydantic import BaseModel

from .agent_response import ToolCall

Status = Literal["pass", "fail", "warn"]

class EvaluatorResult(BaseModel):
    passed: bool
    checks: dict[str, bool]
    warnings: list[str] = []

class ExecutionResult(BaseModel):
    experiment: str
    agent: str
    version: str = ""
    model: str
    prompt: str
    case_id: str
    run_number: int
    input: str
    response: str | None = None
    input_tokens: int
    output_tokens: int
    error: str | None
    timestamp: datetime.datetime
    tool_calls: list[ToolCall] = []

class EvaluationResult(BaseModel):
    experiment: str
    case_id: str
    version: str = ""
    model: str
    prompt: str
    run_number: int
    response: str | None = None
    status: Status = "pass"
    passed: bool
    checks: dict[str, bool]
    warnings: list[str] = []
    evaluator_checks: dict[str, dict[str, bool]] = {}
