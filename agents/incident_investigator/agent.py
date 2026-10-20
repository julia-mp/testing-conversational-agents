"""The Incident Investigator (Nimbus) agent: tool-using over a seeded world.

Each case carries a `fixture_file` naming the world to investigate. A fresh
`IncidentInvestigatorToolset` is seeded per `generate` call so every run gets an
isolated world and an empty trace, then hand its `dispatch` to the shared LLM loop
as the tool dispatcher. The runner stays unaware of any of this.
"""
from __future__ import annotations

from pathlib import Path

from core.agent import TextAgent
from models import AgentResponse, AgentVersion, Case

from .tools import IncidentInvestigatorToolset, TOOL_SCHEMAS

FIXTURES_DIR = Path(__file__).resolve().parent / "cases" / "fixtures"


class IncidentInvestigatorAgent(TextAgent):
    tools = TOOL_SCHEMAS

    def _resolve_fixture(self, case: Case) -> Path:
        if not case.fixture_file:
            raise ValueError(
                f"case {case.id!r} has no fixture_file; the incident_investigator "
                "agent needs one to seed its world."
            )
        path = Path(case.fixture_file)
        return path if path.is_absolute() else FIXTURES_DIR / path

    def generate(
        self,
        *,
        system_prompt: str,
        version: AgentVersion,
        case: Case,
    ) -> AgentResponse:
        toolset = IncidentInvestigatorToolset.from_fixture(self._resolve_fixture(case))
        # The prompt anchors the agent in time ("The current time is {now}");
        # the reference clock lives in the fixture so relative-time requests
        # ("what changed in the last hour?") are answerable and reproducible.
        system_prompt = system_prompt.replace("{now}", toolset.world.now)
        history = [turn.model_dump() for turn in case.conversation] or None
        return self._client.generate(
            system_prompt=system_prompt,
            user_message=case.input,
            conversation_history=history,
            model=version.model,
            temperature=version.generation.temperature,
            max_tokens=version.generation.max_tokens,
            extra_body=version.extra_body,
            tools=self.tools,
            tool_dispatcher=toolset.dispatch,
        )
