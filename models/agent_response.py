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


class AgentResponse(BaseModel):
    response: str | None = None
    input_tokens: float | None = None
    output_tokens: float | None = None
    model: str | None = None
    error: str | None = None
    tool_calls: list[ToolCall] = []
    # Requested generation params the client did NOT apply because the target
    # model rejects them (e.g. GPT-5.5/5.6 and o-series ignore a custom
    # temperature). Maps param name -> the value that was requested but dropped.
    # Empty when every requested param was honored. Persisted so config-variation
    # experiments can tell a real setting from one the model silently ignored.
    dropped_params: dict[str, Any] = {}
