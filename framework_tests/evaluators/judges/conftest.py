import pytest

from models import AgentResponse


class FakeJudgeClient:
    """Stands in for `LiteLLMClient` in judge tests, replaying scripted replies.

    One reply is consumed per call, in order:
      - a `str` is returned as the judge's raw text (give it junk to exercise
        the unparseable path),
      - an `AgentResponse` is returned as is, for replies that need a
        finish_reason or a token count,
      - `None` stands for a provider error carried on the response,
      - an `Exception` instance is raised, as a transport failure would be.

    Every user prompt is recorded in `prompts`, so a test can assert what the
    judge was actually shown.
    """

    def __init__(self, *replies: object) -> None:
        self._replies = list(replies)
        self.prompts: list[str] = []
        self.system_prompts: list[str] = []
        self.kwargs: list[dict] = []

    @property
    def calls(self) -> int:
        return len(self.prompts)

    def generate(self, *, system_prompt, user_message, model, **kwargs) -> AgentResponse:
        self.prompts.append(user_message)
        self.system_prompts.append(system_prompt)
        self.kwargs.append(kwargs)
        assert self._replies, "judge called more times than the test scripted"
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, AgentResponse):
            return reply
        if reply is None:
            return AgentResponse(response=None, error="provider exploded")
        return AgentResponse(response=reply)


@pytest.fixture
def judge_client():
    """Factory for a `FakeJudgeClient`, e.g. `judge_client(reply_a, reply_b)`."""
    return FakeJudgeClient
