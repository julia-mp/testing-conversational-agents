from typing import Any, Literal

from pydantic import BaseModel

class DeterministicChecks(BaseModel):
    must_contain: list[str] = []
    must_not_contain: list[str] = []

class ConversationTurn(BaseModel):
    """One scripted prior turn of a multi-turn case.

    Multi-turn cases fix the conversation context (typically the original
    assignment plus a hand-written assistant draft) so the reply to `input`
    is the only generated - and therefore the only variable - turn.
    """
    role: Literal["user", "assistant"]
    content: str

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

class SetRecallFact(BaseModel):
    """One essential fact the response must recall.

    The fact counts as recalled when ANY entry in `any_of` appears in the
    response as a case-insensitive substring - the alternatives are surface
    forms of the same fact, not separate requirements.
    """
    name: str
    any_of: list[str]

class SetRecallSpec(BaseModel):
    """Declarative recall oracle over a set of essential facts.

    With the default `min_recall: 1.0` every fact is an individual gating
    check. With a lower threshold, the gate is the aggregate recall
    (hits/total >= min_recall) and individual misses are surfaced as
    warnings (behavioral drift), not failures.
    """
    facts: list[SetRecallFact] = []
    min_recall: float = 1.0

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
    # Set by the loader from the directory the case was read from. Lets an
    # evaluator find agent-local resources, e.g. the support module a generated
    # solution imports by bare name.
    agent: str | None = None
    category: str
    difficulty: str
    description: str
    conversation: list[ConversationTurn] = []
    input: str
    reference_response: str | None = None
    checks: DeterministicChecks | None = None
    structural: dict[str, Any] | None = None
    format: dict[str, Any] | None = None
    length: dict[str, Any] | None = None
    set_recall: SetRecallSpec | None = None
    unit_tests: list[UnitTest] | None = None
    tool_calls: ToolCallSpec | None = None
    # LLM-judge specs, keyed by judge style (e.g. "checkeval", "geval",
    # "directional"). Each judge evaluator reads its own sub-spec and validates
    # it; kept a loose mapping here (like `structural`/`format`/`length`) so the
    # Case model doesn't have to know every judge's schema. The judge model and
    # its frozen prompt template live in code, not here — only the case-specific
    # rubric (criteria, thresholds, dimensions) belongs in the case.
    llm_judges: dict[str, Any] | None = None
    fixture: str | None = None
    metadata: dict | None = None
