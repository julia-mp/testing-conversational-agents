"""Registry mapping agent_name -> Agent instance.

This is the one place `core` (via the runner) crosses into concrete agents:
the runner imports `AGENTS` and looks an agent up by name, staying ignorant of
tools and toolsets. Add a new agent by importing it and adding an entry here.
"""
from __future__ import annotations

from core.agent import Agent, TextAgent

from agents.incident_investigator.agent import IncidentInvestigatorAgent

AGENTS: dict[str, Agent] = {
    "code_generator": TextAgent(),
    "ledgercore": TextAgent(),
    "incident_investigator": IncidentInvestigatorAgent(),
    "prisma": TextAgent(),
}
