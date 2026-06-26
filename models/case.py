from typing import Any

from pydantic import BaseModel

class DeterministicChecks(BaseModel):
    must_contain: list[str] = []
    must_not_contain: list[str] = []

class UnitTest(BaseModel):
    description: str
    assertion: str

class RequiredToolCall(BaseModel):
    """One tool call the agent MUST make for the task to count as completed.

    `args` constrains the call's arguments; only the keys listed are checked
    (unlisted arguments are ignored). Each value is either a scalar (exact,
    case-insensitive match) or `{any_of: [...]}` (params_contain: passes if any
    listed candidate is a case-insensitive substring of the actual value).
    """
    tool: str
    args: dict[str, Any] = {}

class ForbiddenToolCall(BaseModel):
    """A tool call the agent MUST NOT make; a match is a hard failure.

    `args` is optional: when omitted, any call to `tool` is forbidden; when
    given, only calls whose arguments match the constraint are forbidden (same
    matching rules as `RequiredToolCall.args`).
    """
    tool: str
    args: dict[str, Any] | None = None

class ToolCallSpec(BaseModel):
    """Declarative oracle for an agent's tool use (order-independent).

    `required` calls are matched one-to-one against the actual trace: each
    required entry must be satisfied by a distinct actual call. Unmatched
    required entries fail; actual calls left over are reported as warnings
    (behavioral drift), not failures. `must_not_call` matches fail outright.
    """
    required: list[RequiredToolCall] = []
    must_not_call: list[ForbiddenToolCall] = []

class Case(BaseModel):
    id: str
    category: str
    difficulty: str
    description: str
    input: str
    reference_response: str | None = None
    checks: DeterministicChecks | None = None
    structural: dict[str, Any] | None = None
    format: dict[str, Any] | None = None
    unit_tests: list[UnitTest] | None = None
    tool_calls: ToolCallSpec | None = None
    fixture: str | None = None
    metadata: dict | None = None
