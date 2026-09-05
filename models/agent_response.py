from typing import Any

from pydantic import BaseModel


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
    tool_calls: list[ToolCall] = []
    # Requested generation params the client did NOT apply because the target
    # model rejects them
    dropped_params: dict[str, Any] = {}
