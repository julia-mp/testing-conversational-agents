from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, ToolCall

_SEGMENTS = ("response", "headline", "body")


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
    """Gate word-count bounds on the response or its headline/body segments.

    Driven by the case's `length` spec: a mapping of segment -> constraints,
    where segment is `response` (whole reply), `headline` (first line), or
    `body` (everything after the first line), and the constraints are
    `min_words` / `max_words` (inclusive bounds). Words are
    whitespace-separated tokens.

    Length is also a behavioral-drift channel, but that signal is computed
    over raw responses in the metrics layer; this evaluator is only the
    functional gate for cases where a length bound IS part of the task.

    length:
      headline: {max_words: 12}
      body: {max_words: 200}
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
        segments = _split_segments(response)
        results: dict[str, bool] = {}

        for segment, constraints in spec.items():
            if segment not in _SEGMENTS:
                results[f"length_unknown_segment:{segment}"] = False
                continue
            if not isinstance(constraints, dict) or not constraints:
                results[f"length_spec_empty:{segment}"] = False
                continue
            words = len(segments[segment].split())
            for key, bound in constraints.items():
                if key == "max_words":
                    results[f"length_{segment}_max_words"] = words <= bound
                elif key == "min_words":
                    results[f"length_{segment}_min_words"] = words >= bound
                else:
                    results[f"length_unknown_key:{segment}.{key}"] = False

        if not results:
            return EvaluatorResult(passed=False, checks={"length_spec_empty": False})

        return EvaluatorResult(passed=all(results.values()), checks=results)
