"""Shared base for LLM-as-a-judge evaluators.

Each style subclasses `LLMJudgeBase` and fills in the frozen template, the
verdict parsing, and the checks/warnings mapping. The judge model and template
are pinned in code rather than in the case, so the judge cannot covary with the
thing under test; a case carries only the rubric, at `Case.llm_judges.<style>`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from importlib.resources import files
from typing import Any

from .caller import JudgeCaller, JudgeCall
from evaluators.base import BaseEvaluator
from models import AgentResponse, Case, EvaluatorResult, ToolCall


def read_prompt(name: str) -> str:
    """Load a frozen judge template (``<name>.md``) from ``judges/prompts/``."""
    resource = files("evaluators.judges").joinpath("prompts", f"{name}.md")
    return resource.read_text(encoding="utf-8").rstrip("\n")


class LLMJudgeBase(JudgeCaller, BaseEvaluator, ABC):
    """Base for per-case LLM judges: set the class attributes, implement `evaluate`."""

    #: Both the `LLMJudgeSpec` field this judge reads its rubric from and the key
    #: it writes to `judge_details`. Must match a field name on `LLMJudgeSpec`,
    #: or the judge silently never runs.
    style: str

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
        """Fail-visible result for a failed judge call.

        Emits a failing gate check rather than a silent drop, so infrastructure
        failures stay filterable in analysis instead of counting as passes.
        """
        return EvaluatorResult(
            passed=False,
            checks={f"{self.style}_judge_ok": False},
            judge_details={self.style: self._details(error=call.error, raw=call.raw)},
        )
