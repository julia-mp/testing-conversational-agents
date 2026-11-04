"""The oracle for an agent's tool use, checked by the `ToolCallEvaluator`."""

from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator


class RequiredToolCall(BaseModel):
    """One tool call the agent MUST make for the task to count as completed.

    `args` checks only the keys listed; each value is a scalar (exact,
    case-insensitive) or `{any_of: [...]}` (passes if any candidate is a
    case-insensitive substring). `result_not_empty` also requires the call to
    have returned something; an errored call never satisfies.

    `result_contains` requires the call to have returned one specific row: a
    single row of the result's list payload must match every listed field
    (strings as a case-insensitive substring, other values by equality).
    """

    model_config = ConfigDict(extra="forbid")

    tool: str
    args: dict[str, Any] = {}
    result_not_empty: bool = False
    result_contains: dict[str, Any] = {}

class ToolCallGroup(BaseModel):
    """A disjunctive (OR / threshold) tool-use requirement.

    Satisfied when at least `min_required` of `any_of` are each matched by a
    DISTINCT actual call. `name` labels the group's check; give distinct names
    when two groups share the same tools.
    """

    model_config = ConfigDict(extra="forbid")

    any_of: list[RequiredToolCall]
    min_required: int = 1
    name: str | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> "ToolCallGroup":
        if not self.any_of:
            raise ValueError("one_of group needs at least one alternative")
        if not (1 <= self.min_required <= len(self.any_of)):
            raise ValueError(
                f"min_required={self.min_required} out of range 1..{len(self.any_of)}"
            )
        return self

class ExpectedToolCallsSpec(BaseModel):
    """Declarative oracle for an agent's tool use (order-independent).

    Each `required` entry must be satisfied by a distinct target and a call that
    names several targets at once covers each of them; `one_of` groups are
    scored independently of `required` and of each other. Unmatched requirements
    fail and leftover actual calls are warnings.
    """

    model_config = ConfigDict(extra="forbid")

    required: list[RequiredToolCall] = []
    one_of: list[ToolCallGroup] = []
