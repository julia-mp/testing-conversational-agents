"""The evaluator entry point: parse the response, run the declared checks."""

import ast

from evaluators.base import BaseEvaluator
from evaluators.code_evaluator import extract_code
from evaluators.format_evaluator import deliverable_missing
from evaluators.static_checks.checks import CHECKS
from models import Case, EvaluatorResult, ToolCall


class StaticCheckEvaluator(BaseEvaluator):
    """Check AST-level properties of the Python code in a response.

    Driven by the case's `static_checks` spec, a mapping of check name -> value.
    The names and the value shapes are validated when the case loads (see
    `StaticCheckSpec`); `checks.CHECKS` holds how each one reads its value.
    """

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.static_checks)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.static_checks.root

        if deliverable_missing(response, test_case):
            return EvaluatorResult(
                passed=True, checks={}, warnings=["no_deliverable:static_checks"]
            )

        _, code = extract_code(response, test_case)
        if not code:
            return EvaluatorResult(passed=False, checks={"static_check_code_extracted": False})

        try:
            tree = ast.parse(code)
        except SyntaxError:
            return EvaluatorResult(passed=False, checks={"static_check_syntax_valid": False})

        results = {
            f"static_check_{key}": CHECKS[key].run(tree, value)
            for key, value in spec.items()
        }

        return EvaluatorResult(passed=all(results.values()), checks=results)
