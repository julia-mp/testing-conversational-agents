from evaluators.base import BaseEvaluator
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, ToolCall

_SEGMENTS = ("response", "headline", "body")
_BOUND_KEYS = ("min_words", "max_words", "hard_max_words")


def _split_segments(response: str) -> dict[str, str]:
    """Split a response into the addressable segments.

    `headline` is the first line of the stripped response and `body` is
    everything after it, mirroring the headline-then-body output contract used
    by text agents. For single-line responses the body is empty (0 words).
    """
    stripped = response.strip()
    headline, _, body = stripped.partition("\n")
    return {"response": stripped, "headline": headline.strip(), "body": body.strip()}


class LengthEvaluator(BaseEvaluator):
    """Bound word counts on the response or its headline/body segments.

    Driven by the case's `length` spec: a mapping of segment -> constraints,
    where segment is `response` (whole reply), `headline` (first line), or
    `body` (everything after the first line). Words are whitespace-separated
    tokens and every bound is inclusive.

    Constraints:
      - `min_words` - gating floor.
      - `max_words` - the budget the agent's prompt states.
      - `hard_max_words` - the ceiling past which overflow stops being drift.

    With `hard_max_words` set, `max_words` becomes a two-band budget: at or
    under it the segment passes; between it and the hard ceiling the overflow
    is a `length_over_budget:<segment>` warning, no gating check; past the hard
    ceiling it is a functional failure.
    
    length:
      headline: {max_words: 12, hard_max_words: 20}
      body: {max_words: 200, hard_max_words: 250}
    """

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.length)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.length or {}

        if deliverable_missing(response, test_case):
            return EvaluatorResult(
                passed=True, checks={}, warnings=["no_deliverable:length"]
            )

        segments = _split_segments(response)
        results: dict[str, bool] = {}
        warnings: list[str] = []

        for segment, constraints in spec.items():
            if segment not in _SEGMENTS:
                results[f"length_unknown_segment:{segment}"] = False
                continue
            if not isinstance(constraints, dict) or not constraints:
                results[f"length_spec_empty:{segment}"] = False
                continue

            for key in constraints:
                if key not in _BOUND_KEYS:
                    results[f"length_unknown_key:{segment}.{key}"] = False

            words = len(segments[segment].split())
            soft_max = constraints.get("max_words")
            hard_max = constraints.get("hard_max_words")

            if "min_words" in constraints:
                results[f"length_{segment}_min_words"] = (
                    words >= constraints["min_words"]
                )

            if hard_max is None:
                if soft_max is not None:
                    results[f"length_{segment}_max_words"] = words <= soft_max
                continue

            if soft_max is not None and hard_max < soft_max:
                results[f"length_bad_bounds:{segment}"] = False
                continue

            results[f"length_{segment}_hard_max_words"] = words <= hard_max
            if soft_max is not None and soft_max < words <= hard_max:
                warnings.append(f"length_over_budget:{segment}")

        if not results:
            return EvaluatorResult(passed=False, checks={"length_spec_empty": False})

        return EvaluatorResult(
            passed=all(results.values()), checks=results, warnings=warnings
        )
