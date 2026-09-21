from typing import Any, Literal

from pydantic import BaseModel

#: Where a failed generation failed
#: ``model``     the provider answered and the answer was unusable: no text,
#:               output truncated at max_tokens, tool budget exhausted.
#: ``transport`` the call never came back: timeout, rate limit, 5xx, or a
#:               request the provider rejected outright.
AgentErrorKind = Literal["model", "transport"]


def is_tool_error(result: Any) -> bool:
    """True if a tool result reports a failed call rather than data.

    Toolsets signal failure (unknown tool, bad arguments, unknown entity) by
    returning a dict with an `error` key.
    """
    return isinstance(result, dict) and "error" in result


class ToolCall(BaseModel):
    """A single tool/function call the agent made during a generation.

    `name` and `arguments` are what the model asked for; `result` is what the
    dispatched tool returned (JSON-serializable). This makes the agent's tool
    use part of the structured, persisted response.
    """
    name: str
    arguments: dict[str, Any] = {}
    result: Any = None
    index: int


class AgentResponse(BaseModel):
    response: str | None = None
    input_tokens: float | None = None
    output_tokens: float | None = None
    model: str | None = None
    error: str | None = None
    # Set whenever `error` is
    error_kind: AgentErrorKind | None = None
    tool_calls: list[ToolCall] = []
    tool_steps_exhausted: bool = False
    max_tool_steps: int | None = None
    # Requested generation params the client did NOT apply because the target
    # model rejects them
    dropped_params: dict[str, Any] = {}
