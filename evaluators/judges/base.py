"""Shared base for LLM-as-a-judge evaluators.

Each style subclasses `LLMJudgeBase` and fills in the frozen template, the
verdict parsing, and the checks/warnings mapping. The judge model and template
are pinned in code rather than in the case, so the judge cannot covary with the
thing under test; a case carries only the rubric, at `Case.llm_judges.<style>`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from functools import lru_cache
from importlib.resources import files
from typing import Any

from .caller import JudgeCaller, JudgeCall
from core.loaders import load_judge_catalog
from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, JudgeStyle, ToolCall


def read_prompt(name: str) -> str:
    """Load a frozen judge template (``<name>.md``) from ``judges/prompts/``."""
    resource = files("evaluators.judges").joinpath("prompts", f"{name}.md")
    return resource.read_text(encoding="utf-8").rstrip("\n")


@lru_cache(maxsize=None)
def _agent_description(agent: str | None) -> str | None:
    """The agent's `agent_description` from its judges.yaml, if it has one."""
    catalog = load_judge_catalog(agent) if agent else None
    return catalog.agent_description if catalog else None


class LLMJudgeBase(JudgeCaller, BaseEvaluator, ABC):
    """Base for per-case LLM judges: set the class attributes, implement `evaluate`."""

    # Matches a same-named field on `LLMJudgeSpec` (enforced at import time there).
    style: JudgeStyle

    def should_run(self, test_case: Case) -> bool:
        return self._spec(test_case) is not None

    @abstractmethod
    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult: ...

    # shared plumbing for subclasses

    @staticmethod
    def _system_prompt(base: str, test_case: Case) -> str:
        """The judge's system prompt, with the agent under evaluation described."""
        description = _agent_description(test_case.agent)
        if not description:
            return base
        return f"{base}\n\nThe agent under evaluation:\n{description.strip()}"

    @staticmethod
    def _format_conversation(test_case: Case) -> str:
        """The case's scripted context plus the user input, as the judge reads it."""
        turns = [f"{t.role.capitalize()}: {t.content}" for t in test_case.conversation]
        turns.append(f"User: {test_case.input}")
        return "\n".join(turns)

    def _spec(self, test_case: Case) -> Any:
        """This judge's rubric from the case, or None when the case doesn't set it."""
        if test_case.llm_judges is None:
            return None
        return getattr(test_case.llm_judges, self.style, None)

    def _error_result(self, call: JudgeCall) -> EvaluatorResult:
        """Unscored result for a failed judge call.

        Emits no checks at all: the judge is the instrument, so its outage is
        the absence of a verdict, not a verdict against the response.
        """
        return EvaluatorResult(
            passed=False,
            checks={},
            error=call.error or "judge call failed",
            judge_details={
                self.style: self._details(
                    error=call.error,
                    raw=call.raw,
                    finish_reason=call.finish_reason,
                    output_tokens=call.output_tokens,
                )
            },
        )
