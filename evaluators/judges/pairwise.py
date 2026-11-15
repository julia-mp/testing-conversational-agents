"""Pairwise judge, for posterior analysis rather than per-case scoring.

Never runs during evaluation and nothing about it lives in a test case. It asks
one question of two stored responses: which of them has a property the other
lacks, answered A, B, both or neither.

Every pair runs in BOTH orderings, mapped back to the pair's own sides ("a" is
the side passed first). A side wins only when both orderings name it; orderings
that disagree are reported as `inconsistent`, a position-bias signal, and count
as no win.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .base import read_prompt
from .caller import JudgeCaller

_SYSTEM_PROMPT = "You are comparing two AI agent responses. Return only valid JSON."
_PADDING_SYSTEM_PROMPT = "You restate code in plain prose. Return only valid JSON."

# The question and output contract sit AFTER the two responses, so the judge
# reads both before it sees what it is asked.
_TEMPLATE = read_prompt("pairwise")
_PADDING_TEMPLATE = read_prompt("padding")

_ANSWERS = ("a", "b", "both", "neither")

# Shown second, side "a" sits in slot B and side "b" in slot A.
_SWAP = {"a": "b", "b": "a", "both": "both", "neither": "neither"}


@dataclass
class PairResult:
    """One pair's outcome, every answer already mapped to the pair's sides.

    `outcome` is a side ("a", "b", "both", "neither") when both orderings
    named it, `inconsistent` when they named different ones, and `failed` when
    either call produced no usable answer.
    """

    outcome: str
    answers: list[str | None]
    reasonings: list[str]
    input_tokens: float = 0
    output_tokens: float = 0
    errors: list[str] = field(default_factory=list)


def _parse_answer(data: dict) -> str:
    """The judge's answer as a slot ("a", "b", "both", "neither"), or ValueError."""
    value = data.get("answer")
    if not isinstance(value, str):
        raise ValueError(f"expected answer A, B, both or neither, got {value!r}")
    answer = value.strip().lower().removeprefix("response ").strip()
    if answer not in _ANSWERS:
        raise ValueError(f"expected answer A, B, both or neither, got {value!r}")
    return answer


class PairwiseJudge(JudgeCaller):
    """Asks one A/B/both/neither question of a pair, in both orderings."""

    def compare(self, context: str, question: str, a: str, b: str) -> PairResult:
        result = PairResult(outcome="failed", answers=[], reasonings=[])
        for first, second, to_side in ((a, b, None), (b, a, _SWAP)):
            prompt = _TEMPLATE.format(context=context, a=first, b=second, question=question)
            call = self._call_judge(_SYSTEM_PROMPT, prompt)
            result.input_tokens += call.input_tokens or 0
            result.output_tokens += call.output_tokens or 0
            answer = None
            if call.ok:
                try:
                    slot = _parse_answer(call.parsed)
                    answer = to_side[slot] if to_side else slot
                except ValueError as exc:
                    result.errors.append(str(exc))
                result.reasonings.append(call.parsed.get("reasoning", ""))
            else:
                result.errors.append(call.error or "judge call failed")
                result.reasonings.append("")
            result.answers.append(answer)

        first, second = result.answers
        if first is None or second is None:
            result.outcome = "failed"
        elif first == second:
            result.outcome = first
        else:
            result.outcome = "inconsistent"
        return result

    def paraphrase(self, code: str) -> tuple[str | None, str | None, dict]:
        """A step-by-step restatement of `code`: text the length control adds.

        Returns (paraphrase, error, details); on failure the paraphrase is None
        and details carry the raw reply, so the failure can be read later.
        """
        call = self._call_judge(_PADDING_SYSTEM_PROMPT, _PADDING_TEMPLATE.format(code=code))
        text = (call.parsed or {}).get("paraphrase") if call.ok else None
        error = call.error
        if call.ok and not (isinstance(text, str) and text.strip()):
            text, error = None, "padding reply had no paraphrase"
        details = dict(call.usage)
        if error:
            details["raw"] = call.raw
        return (text.strip() if text else None), error, details
