from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from core.client import LiteLLMClient


@dataclass
class JudgeCall:
    """Outcome of one judge model call; `parsed` is None whenever `error` is set."""

    parsed: dict[str, Any] | None
    raw: str | None
    error: str | None
    finish_reason: str | None = None
    input_tokens: float | None = None
    output_tokens: float | None = None

    @property
    def usage(self) -> dict[str, float | None]:
        """Token counts for `judge_details`, so each judge setting can be priced."""
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens}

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

    def __init__(
        self,
        client: LiteLLMClient,
        model: str,
        *,
        max_tokens: int = 1024,
        reasoning_effort: str | None = None,
    ) -> None:
        # No temperature: like the agents, the judge samples at provider default.
        # Gemini 3.x guidance is to omit it, and newer models ignore or reject it
        self.client = client
        self.model = model
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort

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
                max_tokens=self.max_tokens,
                reasoning_effort=self.reasoning_effort,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced via JudgeCall.error
            return JudgeCall(parsed=None, raw=None, error=f"{type(exc).__name__}: {exc}")

        raw = resp.response
        usage = {
            "finish_reason": resp.finish_reason,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
        }
        if resp.error or not raw:
            return JudgeCall(
                parsed=None,
                raw=raw,
                error=resp.error or "judge returned no text",
                **usage,
            )
        parsed, parse_error = _parse_json_object(raw)
        if parse_error and resp.finish_reason == "length":
            parse_error = (
                f"judge reply truncated at max_tokens={self.max_tokens} "
                f"(output_tokens={resp.output_tokens}, reasoning included)"
            )
        return JudgeCall(parsed=parsed, raw=raw, error=parse_error, **usage)

    def _details(self, **fields: Any) -> dict[str, Any]:
        """Uniform `judge_details` envelope, stamped with the judge setting."""
        return {
            "judge_model": self.model,
            "reasoning_effort": self.reasoning_effort,
            **fields,
        }
