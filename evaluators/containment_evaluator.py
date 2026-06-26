from models import Case, ToolCall
from evaluators.base import BaseEvaluator, EvaluatorResult

class ContainmentEvaluator(BaseEvaluator):
    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.checks)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        checks = test_case.checks
        results: dict[str, bool] = {}
        response_lower = response.lower()

        results["response_not_empty"] = bool(response and response.strip())

        if checks.must_contain:
            results["must_contain"] = all(
                term.lower() in response_lower
                for term in checks.must_contain
            )

        if checks.must_not_contain:
            results["must_not_contain"] = all(
                term.lower() not in response_lower
                for term in checks.must_not_contain
            )

        return EvaluatorResult(
            passed=all(results.values()),
            checks=results,
        )
