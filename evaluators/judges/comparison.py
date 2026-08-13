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

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

from evaluators.judges.base import JudgeCaller, read_prompt

Verdict = Literal["more", "same", "less"]

_SYSTEM_PROMPT = (
    "You are comparing two AI agent responses on a single behavioral dimension. "
    "Return only valid JSON."
)


@dataclass(frozen=True)
class ComparisonDimension:
    """What the two responses are compared on: the tied MCQ question's id and text."""

    name: str
    description: str


@dataclass
class ComparisonResult:
    """One dimension's verdict, in the frame "B relative to A"."""

    verdict: Verdict
    magnitudes: list[int]
    reasonings: list[str]
    n_failed: int
    disagreed: bool

    @property
    def ok(self) -> bool:
        return self.n_failed == 0


class VerdictStrategy(ABC):
    """How the judge is asked to compare, and how its answer becomes a magnitude.

    Sign convention: a positive magnitude means "B is more X than A". The question
    and output contract are appended AFTER the two responses, not put in the
    system prompt, so the judge does not anchor on the scale before reading.
    """

    _EXTEND_PROMPT = ""

    #: Largest |score| one ordering can return. Two orderings are summed, so a
    #: threshold above 2*MAX_MAGNITUDE can never fire.
    MAX_MAGNITUDE: int = 1

    _INPUT_PROMPT = read_prompt("comparison_input")

    def input_prompt(self, dimension: ComparisonDimension, a: str, b: str) -> str:
        block = f"Dimension: {dimension.name}\n{dimension.description.strip()}"
        return self._INPUT_PROMPT.format(
            dimension_block=block, a=a, b=b, extend_prompt=self._EXTEND_PROMPT
        )

    @abstractmethod
    def interpret(self, data: dict) -> int:
        """Map the parsed judge JSON to a signed magnitude of B vs A.

        Raises ValueError when the verdict is missing or out of range.
        """


class CategoricalStrategy(VerdictStrategy):
    """Judge picks the 3-way verdict directly; maps to a unit magnitude."""

    _EXTEND_PROMPT = read_prompt("comparison_categorical")

    _SCORES = {"less": -1, "same": 0, "more": 1}

    def interpret(self, data: dict) -> int:
        raw = data.get("verdict")
        verdict = raw.strip().lower() if isinstance(raw, str) else raw
        if verdict not in self._SCORES:
            raise ValueError(f"expected one of more/same/less, got {raw!r}")
        return self._SCORES[verdict]


class GradedStrategy(VerdictStrategy):
    """Judge grades intensity on a 5-point scale and returns the signed score."""

    MAX_MAGNITUDE = 2

    _EXTEND_PROMPT = read_prompt("comparison_graded")

    def interpret(self, data: dict) -> int:
        try:
            score = int(data["verdict"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"expected an integer in -2..2, got {data.get('verdict')!r}")
        if score not in range(-2, 3):
            raise ValueError(f"score out of range -2..2: {score}")
        return score


STRATEGIES: dict[str, type[VerdictStrategy]] = {
    "categorical": CategoricalStrategy,
    "graded": GradedStrategy,
}


class ComparisonJudge(JudgeCaller):
    """Compares two stored responses on one dimension, position-bias neutralized."""

    template_version = "comparison-v1"

    def __init__(
        self,
        client,
        model: str,
        *,
        strategy: str = "graded",
        threshold: int = 2,
        **kwargs,
    ) -> None:
        super().__init__(client, model, **kwargs)
        if strategy not in STRATEGIES:
            raise ValueError(
                f"unknown strategy {strategy!r}; known: {', '.join(sorted(STRATEGIES))}"
            )
        self.strategy_name = strategy
        self.strategy = STRATEGIES[strategy]()
        max_reachable = 2 * self.strategy.MAX_MAGNITUDE
        if not (1 <= threshold <= max_reachable):
            raise ValueError(
                f"threshold {threshold} outside 1..{max_reachable} reachable by "
                f"the '{strategy}' strategy; every verdict would be 'same'"
            )
        self.threshold = threshold

    def compare(self, dimension: ComparisonDimension, a: str, b: str) -> ComparisonResult:
        """Compare B against A on `dimension`, running both orderings."""
        primary, primary_reason, primary_failed = self._one_ordering(dimension, a=a, b=b)
        # the reverse ordering reads A-vs-B; negate to put it in the same frame
        reverse, reverse_reason, reverse_failed = self._one_ordering(dimension, a=b, b=a)
        reverse = -reverse

        return ComparisonResult(
            verdict=self._resolve(primary, primary_failed, reverse, reverse_failed),
            magnitudes=[primary, reverse],
            reasonings=[primary_reason, reverse_reason],
            n_failed=int(primary_failed) + int(reverse_failed),
            disagreed=self._disagree(primary, primary_failed, reverse, reverse_failed),
        )

    def _one_ordering(
        self, dimension: ComparisonDimension, a: str, b: str
    ) -> tuple[int, str, bool]:
        """One anonymized A/B call -> (signed magnitude of B vs A, reasoning, failed).

        Never raises: a failed or unparseable call scores 0 and reports failed,
        which the caller drops rather than averaging in.
        """
        call = self._call_judge(_SYSTEM_PROMPT, self.strategy.input_prompt(dimension, a, b))
        if not call.ok:
            return 0, f"comparison failed: {call.error}", True
        try:
            return self.strategy.interpret(call.parsed), call.parsed.get("reasoning", ""), False
        except ValueError as exc:
            return 0, f"comparison failed: {exc}", True

    def _resolve(
        self, primary: int, primary_failed: bool, reverse: int, reverse_failed: bool
    ) -> Verdict:
        """Directional verdict from the two orderings, tolerating a failed call.

        Both good -> aggregate. Exactly one failed -> the survivor's raw
        direction, un-neutralized but better than a false `same`. Both failed ->
        no signal.
        """
        if primary_failed and reverse_failed:
            return "same"
        if primary_failed or reverse_failed:
            survivor = reverse if primary_failed else primary
            return "more" if survivor > 0 else "less" if survivor < 0 else "same"
        return self._aggregate(primary, reverse)

    def _aggregate(self, primary: int, reverse: int) -> Verdict:
        """Combine both orderings (already in one frame) into a verdict.

        Opposite signs contradict, so abstain to `same`; otherwise sum and call
        it drift once the combined intensity reaches the threshold.
        """
        if primary * reverse < 0:
            return "same"
        combined = primary + reverse
        if abs(combined) >= self.threshold:
            return "more" if combined > 0 else "less"
        return "same"

    @staticmethod
    def _disagree(
        primary: int, primary_failed: bool, reverse: int, reverse_failed: bool
    ) -> bool:
        """True when both orderings produced a signal yet disagree on direction.

        Any mismatch counts, including one saying `same` while the other picks a
        side. A failed ordering has no signal, so it never disagrees.
        """
        if primary_failed or reverse_failed:
            return False
        sign = lambda x: (x > 0) - (x < 0)
        return sign(primary) != sign(reverse)
