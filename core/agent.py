"""The Agent contract the runner programs against.

The runner is agent-agnostic: it looks an agent up by name in the registry
(see `agents/registry.py`) and calls `generate(...)`, passing the per-version
config (`AgentVersion`) and the per-case data (`Case`). Concrete agents decide
for themselves whether they expose tools and how a toolset is seeded from the
case's fixture.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from core.client import LiteLLMClient
from models import AgentResponse, AgentVersion, Case


@runtime_checkable
class Agent(Protocol):
    """Structural contract: anything with this `generate` is an Agent."""

    def generate(
        self,
        *,
        system_prompt: str,
        version: AgentVersion,
        case: Case,
    ) -> AgentResponse: ...


class TextAgent:
    """Default agent with no tools.

    Used by text-only agents (code generator, text reviewer). Tool-using agents
    subclass this and override `generate` to bind a per-case toolset.
    """

    def __init__(self) -> None:
        self._client = LiteLLMClient()

    def generate(
        self,
        *,
        system_prompt: str,
        version: AgentVersion,
        case: Case,
    ) -> AgentResponse:
        history = [turn.model_dump() for turn in case.conversation] or None
        return self._client.generate(
            system_prompt=system_prompt,
            user_message=case.input,
            model=version.model,
            temperature=version.generation.temperature,
            max_tokens=version.generation.max_tokens,
            extra_body=version.extra_body,
            conversation_history=history,
        )
