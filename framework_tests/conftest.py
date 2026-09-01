from pathlib import Path
import sys

import pytest

# Ensure project root is importable when pytest is invoked from any location.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models import AgentResponse


class FakeJudgeClient:
    """Stands in for `LiteLLMClient` in judge tests, replaying scripted replies.

    One reply is consumed per call, in order:
      - a `str` is returned as the judge's raw text (give it junk to exercise
        the unparseable path),
      - `None` stands for a provider error carried on the response,
      - an `Exception` instance is raised, as a transport failure would be.

    Every user prompt is recorded in `prompts`, so a test can assert what the
    judge was actually shown.
    """

    def __init__(self, *replies: object) -> None:
        self._replies = list(replies)
        self.prompts: list[str] = []

    @property
    def calls(self) -> int:
        return len(self.prompts)

    def generate(self, *, system_prompt, user_message, model, **kwargs) -> AgentResponse:
        self.prompts.append(user_message)
        assert self._replies, "judge called more times than the test scripted"
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if reply is None:
            return AgentResponse(response=None, error="provider exploded")
        return AgentResponse(response=reply)


@pytest.fixture
def judge_client():
    """Factory for a `FakeJudgeClient`, e.g. `judge_client(reply_a, reply_b)`."""
    return FakeJudgeClient
