"""The evaluator entry point: parse the response, run the declared checks."""

import ast

from evaluators.base import BaseEvaluator
from evaluators.code_evaluator import extract_python_code
from evaluators.structural.checks import CHECKS
from models import Case, EvaluatorResult, ToolCall


class StructuralEvaluator(BaseEvaluator):
    """Check AST-level properties of the Python code in a response.

    Driven by the case's `structural` spec, a mapping of check name -> value;
    see `checks.CHECKS` for the supported names and how each reads its value.
    """

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.structural)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.structural

        code = extract_python_code(response)
        if not code:
            return EvaluatorResult(passed=False, checks={"structural_code_extracted": False})

        try:
            tree = ast.parse(code)
        except SyntaxError:
            return EvaluatorResult(passed=False, checks={"structural_syntax_valid": False})

        results = {
            f"structural_{key}": check.run(tree, spec[key])
            for key, check in CHECKS.items()
            if key in spec
        }
        results.update(
            {f"structural_unknown_key:{key}": False for key in set(spec) - CHECKS.keys()}
        )

        if not results:
            return EvaluatorResult(passed=False, checks={"structural_spec_empty": False})

        return EvaluatorResult(passed=all(results.values()), checks=results)
