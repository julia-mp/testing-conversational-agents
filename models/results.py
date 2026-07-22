import datetime
from typing import Any, Literal
from pydantic import BaseModel

from .agent_response import ToolCall

Status = Literal["pass", "fail", "warn"]

class EvaluatorResult(BaseModel):
    passed: bool
    checks: dict[str, bool]
    warnings: list[str] = []
    # Structured, non-boolean judge output (score, per-criterion verdicts,
    # rationale, judge model, template version). Keyed by judge style so
    # several judges on one case don't collide; the inner shape is
    # judge-specific. Empty for deterministic evaluators. Persisted so the
    # raw scores survive to disk for judge calibration and drift analysis,
    # which the bool-only `checks` cannot carry.
    judge_details: dict[str, Any] = {}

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
    # Merged judge_details from every judge that ran on this execution, keyed
    # by judge style. Mirrors the per-judge structure from EvaluatorResult;
    # this is the calibration/drift store that reaches the processed JSONL.
    judge_details: dict[str, Any] = {}
