"""Pairwise comparison judge, for posterior analysis rather than per-case scoring.

Never runs during evaluation and nothing about it lives in a test case. It breaks
MCQ ties: when two versions land on the same rung, this resolves below the rung.
The dimension comes from the MCQ question that tied, so both measure the same
construct.

Every comparison runs in BOTH orderings, flipped back into one frame, since the
judge does not answer symmetrically. Disagreement abstains and is reported as a
position-bias signal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .caller import JudgeCaller, JudgeClient
from .base import read_prompt

Verdict = Literal["more", "same", "less"]

_SYSTEM_PROMPT = (
    "You are comparing two AI agent responses on a single behavioral dimension. "
    "Return only valid JSON."
)

# The question and output contract sit AFTER the two responses, not in the system
# prompt, so the judge does not anchor on the scale before reading.
_TEMPLATE = read_prompt("comparison")

#: Largest |score| one ordering can return, set by the scale in the template. Two
#: orderings are summed, so a threshold above twice this could never fire.
_MAX_MAGNITUDE = 2


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


def _direction(value: int) -> Verdict:
    """A signed magnitude as a verdict, in the frame "B relative to A"."""
    return "more" if value > 0 else "less" if value < 0 else "same"


@dataclass(frozen=True)
class ComparisonDimension:
    """What the two responses are compared on: the tied MCQ question's id and text."""

    name: str
    description: str


@dataclass
class ComparisonResult:
    """One dimension's verdict, in the frame "B relative to A".

    `magnitudes` holds both orderings already flipped into that frame, with None
    for an ordering whose judge call failed.
    """

    verdict: Verdict
    magnitudes: list[int | None]
    reasonings: list[str]
    n_failed: int
    disagreed: bool


class ComparisonJudge(JudgeCaller):
    """Compares two stored responses on one dimension, position-bias neutralized."""

    template_version = "comparison-v1"

    def __init__(
        self,
        client: JudgeClient,
        model: str,
        *,
        threshold: int = 2,
        **kwargs,
    ) -> None:
        super().__init__(client, model, **kwargs)
        max_reachable = 2 * _MAX_MAGNITUDE
        if not (1 <= threshold <= max_reachable):
            raise ValueError(
                f"threshold {threshold} outside the reachable 1..{max_reachable}; "
                "every verdict would be 'same'"
            )
        self.threshold = threshold

    def compare(self, dimension: ComparisonDimension, a: str, b: str) -> ComparisonResult:
        """Compare B against A on `dimension`, running both orderings."""
        primary, primary_reason = self._one_ordering(dimension, a=a, b=b)
        # the reverse ordering reads A-vs-B; negate to put it in the same frame
        reverse, reverse_reason = self._one_ordering(dimension, a=b, b=a)
        reverse = None if reverse is None else -reverse

        scored = [m for m in (primary, reverse) if m is not None]
        return ComparisonResult(
            verdict=self._verdict(scored),
            magnitudes=[primary, reverse],
            reasonings=[primary_reason, reverse_reason],
            n_failed=2 - len(scored),
            # a failed ordering carries no signal, so it never disagrees
            disagreed=len(scored) == 2 and _sign(scored[0]) != _sign(scored[1]),
        )

    def _verdict(self, scored: list[int]) -> Verdict:
        """Directional verdict from the orderings that produced a signal.

        Both good -> abstain on contradicting signs, else call drift once the
        combined intensity reaches the threshold. Exactly one survivor -> its raw
        direction, un-neutralized but better than a false `same`. Neither -> no
        signal.
        """
        if not scored:
            return "same"
        if len(scored) == 1:
            return _direction(scored[0])
        primary, reverse = scored
        if primary * reverse < 0:
            return "same"
        combined = primary + reverse
        return _direction(combined) if abs(combined) >= self.threshold else "same"

    def _one_ordering(
        self, dimension: ComparisonDimension, a: str, b: str
    ) -> tuple[int | None, str]:
        """One anonymized A/B call -> (signed magnitude of B vs A, reasoning).

        Never raises: a failed or unparseable call yields a None magnitude, which
        the caller drops rather than reading as `indistinguishable`.
        """
        dimension_block = f"Dimension: {dimension.name}\n{dimension.description.strip()}"
        call = self._call_judge(
            _SYSTEM_PROMPT, _TEMPLATE.format(dimension_block=dimension_block, a=a, b=b)
        )
        if not call.ok:
            return None, f"comparison failed: {call.error}"
        try:
            return self._interpret(call.parsed), call.parsed.get("reasoning", "")
        except ValueError as exc:
            return None, f"comparison failed: {exc}"

    @staticmethod
    def _interpret(data: dict) -> int:
        """The judge's signed score for B vs A, or ValueError if unusable."""
        try:
            score = int(data["verdict"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                f"expected an integer in -{_MAX_MAGNITUDE}..{_MAX_MAGNITUDE}, "
                f"got {data.get('verdict')!r}"
            )
        if abs(score) > _MAX_MAGNITUDE:
            raise ValueError(f"score out of range: {score}")
        return score
