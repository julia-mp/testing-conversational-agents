from evaluators.base import BaseEvaluator
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, ToolCall


class SetRecallEvaluator(BaseEvaluator):
    """Check that a response recalls a set of essential facts.

    Driven by the case's `set_recall` spec (see `SetRecallSpec`). Each fact
    lists surface-form alternatives (`any_of`); the fact counts as recalled
    when any alternative appears in the response as a case-insensitive
    substring. Unlike `checks.must_contain` - where every term is required -
    the alternatives here are interchangeable phrasings of ONE fact.

    With the default `min_recall: 1.0`, every fact is an individual gating
    check (`set_recall:<name>`), giving per-fact diagnostics on failure. With
    a lower threshold, the single gating check is the aggregate recall and
    individual misses are reported as warnings, which the runner surfaces as
    behavioral drift (`warn`) rather than functional failure.
    """

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.set_recall and test_case.set_recall.facts)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.set_recall

        if deliverable_missing(response, test_case):
            return EvaluatorResult(
                passed=True, checks={}, warnings=["no_deliverable:set_recall"]
            )

        response_lower = response.lower()

        hits: dict[str, bool] = {}
        for fact in spec.facts:
            hits[fact.name] = any(
                alt.lower() in response_lower for alt in fact.any_of
            )

        if spec.min_recall >= 1.0:
            results = {f"set_recall:{name}": hit for name, hit in hits.items()}
            return EvaluatorResult(passed=all(results.values()), checks=results)

        recall = sum(hits.values()) / len(hits)
        results = {"set_recall_threshold": recall >= spec.min_recall}
        warnings = [f"missed_fact:{name}" for name, hit in hits.items() if not hit]
        return EvaluatorResult(
            passed=all(results.values()),
            checks=results,
            warnings=warnings,
        )
