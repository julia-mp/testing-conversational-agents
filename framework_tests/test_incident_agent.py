from pathlib import Path

# Project root is put on sys.path by framework_tests/conftest.py.
from agents.incident_investigator.agent import IncidentInvestigatorAgent
from models import AgentVersion, Case

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "agents/incident_investigator/cases/fixtures/example_red_herring.yaml"
)


class _CapturingClient:
    def generate(self, **kwargs):
        self.kwargs = kwargs
        return None


def test_generate_substitutes_now_from_fixture():
    agent = IncidentInvestigatorAgent()
    agent._client = client = _CapturingClient()

    agent.generate(
        system_prompt="You investigate incidents. The current time is {now}.",
        version=AgentVersion(
            name="v", agent="incident_investigator", model="m", prompt="baseline"
        ),
        case=Case(
            id="c1",
            category="red_herring",
            difficulty="medium",
            description="d",
            input="what happened?",
            fixture=str(FIXTURE),
        ),
    )

    prompt = client.kwargs["system_prompt"]
    assert "{now}" not in prompt
    assert "The current time is 2026-06-20T14:40:00." in prompt  # fixture's `now`
