import ast

from evaluation.functional.base import BaseEvaluator
from evaluation.functional.code_evaluator import extract_python_code
from models import Case, EvaluatorResult


def _count_functions(tree: ast.AST) -> int:
    return sum(
        1 for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )


def _uses_comprehension(tree: ast.AST) -> bool:
    return any(
        isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp))
        for node in ast.walk(tree)
    )


def _has_recursion(tree: ast.AST) -> bool:
    for func in ast.walk(tree):
        if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(func):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == func.name
            ):
                return True
    return False


def _has_type_hints(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.returns is not None:
                return True
            if any(arg.annotation is not None for arg in node.args.args):
                return True
    return False


def _has_docstrings(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                return True
    return False


def _uses_context_manager(tree: ast.AST) -> bool:
    return any(
        isinstance(node, (ast.With, ast.AsyncWith))
        for node in ast.walk(tree)
    )


def _uses_fstrings(tree: ast.AST) -> bool:
    return any(isinstance(node, ast.JoinedStr) for node in ast.walk(tree))


_CHECKS = {
    "min_functions": lambda tree, v: _count_functions(tree) >= v,
    "uses_comprehension": lambda tree, v: _uses_comprehension(tree) == v,
    "no_recursion": lambda tree, v: not _has_recursion(tree),
    "no_fstrings": lambda tree, v: not _uses_fstrings(tree),
    "has_type_hints": lambda tree, v: _has_type_hints(tree) == v,
    "has_docstrings": lambda tree, v: _has_docstrings(tree) == v,
    "uses_context_manager": lambda tree, v: _uses_context_manager(tree) == v,
}


class StructuralEvaluator(BaseEvaluator):
    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.structural)

    def evaluate(self, response: str, test_case: Case) -> EvaluatorResult:
        structural = test_case.structural
        results: dict[str, bool] = {}

        code = extract_python_code(response)
        if not code:
            return EvaluatorResult(passed=False, checks={"structural_code_extracted": False})

        try:
            tree = ast.parse(code)
        except SyntaxError:
            return EvaluatorResult(passed=False, checks={"structural_syntax_valid": False})

        for key, check_fn in _CHECKS.items():
            if key in structural:
                results[f"structural_{key}"] = check_fn(tree, structural[key])

        return EvaluatorResult(passed=all(results.values()), checks=results)
