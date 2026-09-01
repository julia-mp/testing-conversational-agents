from evaluators.base import BaseEvaluator
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, ToolCall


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

    Driven by the case's `length` spec: a mapping of segment -> bounds, where
    segment is `response` (whole reply), `headline` (first line), or `body`
    (everything after the first line). Words are whitespace-separated tokens and
    every bound is inclusive.

        length:
          headline: {max_words: 12, hard_max_words: 20}
          body: {max_words: 200, hard_max_words: 250}

    `max_words` alone gates. Adding `hard_max_words` turns it into a two-band
    budget: the hard ceiling gates, and overflow between the two is reported as
    a `length_over_budget:<segment>` warning (behavioral drift, not a
    regression).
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
        results: dict[str, bool] = {
            f"length_unknown_segment:{name}": False
            for name in sorted(set(spec) - set(segments))
        }
        warnings: list[str] = []

        for segment, bounds in spec.items():
            if segment not in segments:
                continue
            words = len(segments[segment].split())
            soft_max = bounds.get("max_words")
            hard_max = bounds.get("hard_max_words")

            if hard_max is not None:
                results[f"length_{segment}_hard_max_words"] = words <= hard_max
                if soft_max is not None and soft_max < words <= hard_max:
                    warnings.append(f"length_over_budget:{segment}")
            elif soft_max is not None:
                results[f"length_{segment}_max_words"] = words <= soft_max

        if not results:
            return EvaluatorResult(passed=False, checks={"length_spec_empty": False})

        return EvaluatorResult(
            passed=all(results.values()), checks=results, warnings=warnings
        )
