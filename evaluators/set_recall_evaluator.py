from evaluators.base import BaseEvaluator
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, ToolCall


class SetRecallEvaluator(BaseEvaluator):
    """Check that a response recalls a set of essential facts.

    Driven by the case's `set_recall` spec (see `SetRecallSpec`). Each fact
    lists surface-form alternatives (`any_of`) and is recalled when any of them
    appears in the response as a case-insensitive substring. Unlike
    `checks.must_contain` - where every term is required - the alternatives here
    are interchangeable phrasings of ONE fact. Every fact is an individual
    gating check (`set_recall:<name>`), so a failure names the missed fact.
    """

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.set_recall and test_case.set_recall.facts)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        if deliverable_missing(response, test_case):
            return EvaluatorResult(
                passed=True, checks={}, warnings=["no_deliverable:set_recall"]
            )

        response_lower = response.lower()
        results = {
            f"set_recall:{fact.name}": any(
                alt.lower() in response_lower for alt in fact.any_of
            )
            for fact in test_case.set_recall.facts
        }
        return EvaluatorResult(passed=all(results.values()), checks=results)
