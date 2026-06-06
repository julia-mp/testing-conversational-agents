from pydantic import BaseModel

class AgentResponse(BaseModel):
    response: str | None = None
    input_tokens: float | None = None
    output_tokens: float | None = None
    model: str | None = None
    error: str | None = None
