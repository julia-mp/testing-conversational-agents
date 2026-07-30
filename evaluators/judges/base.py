"""Shared base for LLM-as-a-judge evaluators.

Every judge style (CheckEval, MCQ, directional, ...) subclasses
`LLMJudgeBase` and fills in only what differs: the frozen prompt template,
how many judge calls it makes, how it parses the verdict, and how that verdict
maps onto `checks` / `warnings` / `judge_details`. The base owns the parts
that must be identical across styles: the model call, JSON parsing, the
`judge_details` envelope, and the `should_run` gate, so the judge stays a
controlled, frozen constant across every version/model an experiment compares.

The judge model and template are pinned in code (not in the case) on purpose:
if the judge covaried with the thing under test the comparison would be
confounded. A case only carries the rubric, under `Case.llm_judges[<style>]`.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Protocol

from evaluators.base import BaseEvaluator
from models import AgentResponse, Case, EvaluatorResult, ToolCall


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
    """Outcome of one judge model call.

    `parsed` is the decoded JSON object (always a dict) on success, `None`
    when the call or the JSON parse failed. `raw` is the model's text (kept
    for `judge_details` and debugging), and `error` is a human-readable
    reason on failure, `None` on success.
    """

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


class LLMJudgeBase(BaseEvaluator, ABC):
    """Template-method base every LLM judge extends.

    Subclasses set the two class attributes and implement `evaluate`, calling
    `_call_judge` for each model round-trip and returning a result whose
    `judge_details` is keyed by `self.style`.
    """

    #: Key this judge reads from `Case.llm_judges` and writes to
    #: `judge_details`.
    style: str

    template_version: str

    def __init__(
        self,
        client: JudgeClient,
        model: str,
        *,
        max_tokens: int = 1024,
        temperature: float | None = 0.0,
    ) -> None:
        # `client` and `model` are injected rather than constructed here so the
        # judge model stays an explicit, pinned choice made once by the factory.
        # temperature defaults to 0.0 for determinism; models that reject a custom
        # temperature drop it (the client records that), so this is best-effort,
        # not guaranteed.
        self.client = client
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.llm_judges) and self.style in test_case.llm_judges

    @abstractmethod
    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult: ...

    # shared plumbing for subclasses

    def _spec(self, test_case: Case) -> Any:
        """This judge's raw sub-spec from the case (None if absent)."""
        return (test_case.llm_judges or {}).get(self.style)

    def _call_judge(self, system_prompt: str, user_prompt: str) -> JudgeCall:
        """Call the frozen judge model once and parse its JSON verdict.

        Never raises: an API exception, an empty completion, or unparseable
        output all come back as a `JudgeCall` with error set, so a single
        judge error degrades one row rather than aborting the evaluation pass.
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
        """Uniform `judge_details` envelope for this judge.

        Always stamps the judge model and frozen template version so every
        stored judgment is self-describing for calibration.
        """
        return {
            "judge_model": self.model,
            "template_version": self.template_version,
            **fields,
        }

    def _error_result(self, call: JudgeCall) -> EvaluatorResult:
        """Fail-visible result for a failed judge call.

        A judge infrastructure failure is neither a clean pass nor a silent
        drop: it emits a failing gate check and records the reason + raw text
        in `judge_details`, so these rows are visible and filterable in
        analysis instead of being counted as passes.
        """
        return EvaluatorResult(
            passed=False,
            checks={f"{self.style}_judge_ok": False},
            judge_details={self.style: self._details(error=call.error, raw=call.raw)},
        )
