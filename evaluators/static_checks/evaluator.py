"""The evaluator entry point: parse the response, run the declared checks."""

import ast

from evaluators.base import BaseEvaluator
from evaluators.code_evaluator import extract_code
from evaluators.format_evaluator import deliverable_missing
from evaluators.ast_utils import called_names
from evaluators.static_checks.checks import CHECKS, follows_record_pattern, logs_percent_style
from models import Case, EvaluatorResult, ToolCall


def _context_creates_logger(code_context: str | None) -> bool:
    """True when the module a case hands over already calls `get_logger`."""
    if not code_context:
        return False
    try:
        return "get_logger" in called_names(ast.parse(code_context))
    except SyntaxError:
        return False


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
        if "logging_style" in spec and _context_creates_logger(test_case.code_context):
            results["static_check_logging_style"] = (
                logs_percent_style(tree, logger_in_scope=True) == spec["logging_style"]
            )

        # Secondary reading of the record convention, reported, never gating
        warnings = []
        if (
            spec.get("record_class_pattern") is True
            and not results["static_check_record_class_pattern"]
            and follows_record_pattern(tree, any_base=True)
        ):
            warnings.append("record_class_pattern:any_base_only")

        return EvaluatorResult(passed=all(results.values()), checks=results, warnings=warnings)
