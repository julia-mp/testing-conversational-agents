"""Shared base for LLM-as-a-judge evaluators.

Each style subclasses `LLMJudgeBase` and fills in the frozen template, the
verdict parsing, and the checks/warnings mapping. The judge model and template
are pinned in code rather than in the case, so the judge cannot covary with the
thing under test; a case carries only the rubric, at `Case.llm_judges.<style>`.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, Protocol

from evaluators.base import BaseEvaluator
from models import AgentResponse, Case, EvaluatorResult, ToolCall


def read_prompt(name: str) -> str:
    """Load a frozen judge template (``<name>.md``) from ``judges/prompts/``."""
    resource = files("evaluators.judges").joinpath("prompts", f"{name}.md")
    return resource.read_text(encoding="utf-8").rstrip("\n")


class JudgeClient(Protocol):
    """The slice of ``LiteLLMClient`` a judge needs."""

    def generate(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float | None = ...,
        max_tokens: int = ...,
    ) -> AgentResponse: ...


@dataclass
class JudgeCall:
    """Outcome of one judge model call; `parsed` is None whenever `error` is set."""

    parsed: dict[str, Any] | None
    raw: str | None
    error: str | None

    @property
    def ok(self) -> bool:
        return self.error is None and self.parsed is not None


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def _parse_json_object(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    """Decode a JSON object from a judge reply, tolerating a ```code fence```."""
    text = raw.strip()
    match = _JSON_FENCE_RE.search(text)
    if match:
        text = match.group(1).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"judge JSON parse failed: {exc}"
    if not isinstance(obj, dict):
        return None, "judge JSON was not an object"
    return obj, None


class JudgeCaller:
    """Owns the frozen judge call, and nothing about test cases."""

    template_version: str

    def __init__(
        self,
        client: JudgeClient,
        model: str,
        *,
        max_tokens: int = 1024,
        temperature: float | None = 0.0,
    ) -> None:
        # Best-effort determinism: models that reject a custom temperature drop
        # it (the client records that).
        self.client = client
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

    def _call_judge(self, system_prompt: str, user_prompt: str) -> JudgeCall:
        """Call the frozen judge model once and parse its JSON verdict.

        Never raises: API errors, empty completions and unparseable output all
        come back as a `JudgeCall` with `error` set.
        """
        try:
            resp = self.client.generate(
                system_prompt=system_prompt,
                user_message=user_prompt,
                model=self.model,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced via JudgeCall.error
            return JudgeCall(parsed=None, raw=None, error=f"{type(exc).__name__}: {exc}")

        raw = resp.response
        if resp.error or not raw:
            return JudgeCall(
                parsed=None,
                raw=raw,
                error=resp.error or "judge returned no text",
            )
        parsed, parse_error = _parse_json_object(raw)
        return JudgeCall(parsed=parsed, raw=raw, error=parse_error)

    def _details(self, **fields: Any) -> dict[str, Any]:
        """Uniform `judge_details` envelope, stamped with judge model and template version."""
        return {
            "judge_model": self.model,
            "template_version": self.template_version,
            **fields,
        }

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
