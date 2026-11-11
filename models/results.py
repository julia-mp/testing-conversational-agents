import datetime
from typing import Any, Literal
from pydantic import BaseModel

from .agent_response import ToolCall

#: Outcome of one evaluated run.
#:
#: `pass` / `warn` / `fail` are verdicts about the agent: the run was scored and
#: this is what the oracle found.
#:
#: The other two are the absence of a verdict, split by which half of the run
#: failed to happen:
#:
#: * `no_response` - generation produced nothing to judge (provider timeout,
#:   rate limit, empty completion).
#: * `error` - there was a response, but the evaluator could not score it (a
#:   judge call that failed or returned unusable JSON).
#:
#: A run that produced no text because it hit max_tokens is not among them: it
#: is a `fail`, since staying within the configured budget is part of the task.
Status = Literal["pass", "fail", "warn", "error", "no_response"]

class EvaluatorResult(BaseModel):
    passed: bool
    checks: dict[str, bool]
    warnings: list[str] = []
    judge_details: dict[str, Any] = {}
    # Set when the evaluator itself could not produce a verdict
    error: str | None = None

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
    # "model" or "transport"; Purely diagnostic, nothing branches on it
    error_kind: str | None = None
    timestamp: datetime.datetime
    tool_calls: list[ToolCall] = []
    tool_steps_exhausted: bool = False
    max_tool_steps: int | None = None
    finish_reason: str | None = None

class EvaluationResult(BaseModel):
    experiment: str
    case_id: str
    version: str = ""
    model: str
    prompt: str
    run_number: int
    response: str | None = None
    status: Status = "pass"
    # None for `error` and `no_response`
    passed: bool | None = None
    checks: dict[str, bool]
    warnings: list[str] = []
    evaluator_checks: dict[str, dict[str, bool]] = {}
    # Merged judge_details from every judge that ran on this execution, keyed by judge style
    judge_details: dict[str, Any] = {}
    error: str | None = None
    # Experiment whose verdict was copied here (`VerdictDonor`); None when scored in this run
    reused_from: str | None = None
