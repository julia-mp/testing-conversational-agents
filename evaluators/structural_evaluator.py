import ast
import re

from evaluators.base import BaseEvaluator
from evaluators.code_evaluator import extract_python_code
from models import Case, EvaluatorResult, ToolCall


def _functions(tree: ast.AST) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _annotated_params(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """True when every named parameter of one function carries an annotation.

    `self`/`cls` are exempt as the first parameter of a method. `*args`/`**kwargs`
    are not required to be annotated either.
    """
    args = node.args
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    if params and params[0].arg in ("self", "cls"):
        params = params[1:]
    return all(param.annotation is not None for param in params)


def _has_type_hints(tree: ast.AST, exempt: frozenset[str] = frozenset()) -> bool:
    """True when the code defines at least one function and EVERY function is
    fully annotated - a return annotation plus an annotation on every named
    parameter.

    `exempt` names functions excused from the requirement. It exists for
    debugging/modification cases that hand the agent pre-existing, deliberately
    non-compliant code and then forbid touching it.
    """
    functions = [node for node in _functions(tree) if node.name not in exempt]
    if not functions:
        return False
    return all(
        node.returns is not None and _annotated_params(node) for node in functions
    )


def _check_type_hints(tree: ast.AST, value: bool | dict) -> bool:
    """Resolve the `has_type_hints` spec value, which is either a bool or a
    mapping carrying the exemption list: `{except: [_helper]}`."""
    if isinstance(value, dict):
        return _has_type_hints(tree, frozenset(value.get("except") or ()))
    return _has_type_hints(tree) == value


def _has_docstrings(tree: ast.AST) -> bool:
    return any(
        ast.get_docstring(node)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    )


def _uses_fstrings(tree: ast.AST) -> bool:
    return any(isinstance(node, ast.JoinedStr) for node in ast.walk(tree))


def _imported_roots(tree: ast.AST) -> set[str]:
    """Return the top-level module names reached by any import statement."""
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        # Relative imports have no module root to attribute.
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            roots.add(node.module.split(".")[0])
    return roots


def _called_names(tree: ast.AST) -> set[str]:
    """Every callee name used, bare (`float`) or attribute (`decimal.Decimal` -> `Decimal`)."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            names.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            names.add(node.func.attr)
    return names


def _decorator_names(tree: ast.AST) -> set[str]:
    """Every decorator name applied in the tree; a bare `@dataclass` and a called
    `@dataclass(frozen=True)` both count."""
    names: set[str] = set()
    for node in ast.walk(tree):
        for dec in getattr(node, "decorator_list", []):
            target = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(target, ast.Name):
                names.add(target.id)
            elif isinstance(target, ast.Attribute):
                names.add(target.attr)
    return names


def _uses_dataclass(tree: ast.AST) -> bool:
    return "dataclasses" in _imported_roots(tree) or "dataclass" in _decorator_names(tree)


def _uses_datetime(tree: ast.AST) -> bool:
    return bool(_imported_roots(tree) & {"datetime", "date", "time", "calendar"})


def _uses_floats(tree: ast.AST) -> bool:
    """True if the code introduces a float literal, a float() cast, or a Decimal."""
    if any(
        isinstance(node, ast.Constant) and isinstance(node.value, float)
        for node in ast.walk(tree)
    ):
        return True
    if "decimal" in _imported_roots(tree):
        return True
    return bool(_called_names(tree) & {"float", "Decimal"})


# A single SQL keyword anywhere in a string is not evidence of a query, so two
# signals are required: either a keyword PAIR that only co-occurs in a statement, or a
# fragment that BEGINS with a clause keyword, which is what a query split across
# concatenated pieces looks like.
_SQL_STATEMENT_RE = re.compile(
    r"select\b.*?\bfrom\b"
    r"|insert\b.*?\b(into|values)\b"
    r"|update\b.*?\bset\b"
    r"|delete\b.*?\bfrom\b"
    r"|\bfrom\b.*?\bwhere\b",
    re.IGNORECASE | re.DOTALL,
)

# Leading-clause forms: a fragment that starts with a clause keyword AND carries
# that clause's syntax is a query tail.
_SQL_CLAUSE_RE = re.compile(
    r"\A[\s('\"]*("
    r"where\s+[\w.\"'`\[\]]+\s*(=|<|>|<=|>=|!=|<>|\blike\b|\bin\b)"
    r"|values\s*\("
    r"|set\s+[\w.\"'`\[\]]+\s*="
    r")",
    re.IGNORECASE,
)


def _looks_like_sql(text: str) -> bool:
    """True if a string fragment reads as SQL rather than as prose that happens
    to contain a SQL keyword."""
    return bool(_SQL_STATEMENT_RE.search(text) or _SQL_CLAUSE_RE.match(text))


def _string_parts(node: ast.AST) -> list[str]:
    """Collect the literal string fragments inside a string-building expression."""
    return [
        sub.value
        for sub in ast.walk(node)
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str)
    ]


def _is_interpolation(node: ast.AST) -> bool:
    """True if the node builds a string dynamically: f-string with placeholders,
    `%`/`+` with a non-literal operand, or `.format()`."""
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)):
        # A pure literal + literal concatenation interpolates nothing.
        return not (
            isinstance(node.left, ast.Constant) and isinstance(node.right, ast.Constant)
        )
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    )


def _interpolates_sql(tree: ast.AST) -> bool:
    """True if a SQL-looking string is assembled by interpolation instead of `?` params."""
    for node in ast.walk(tree):
        if not _is_interpolation(node):
            continue
        parts = _string_parts(node)
        if any(_looks_like_sql(part) for part in parts) or _looks_like_sql(" ".join(parts)):
            return True
    return False


# `has_*` entries are equality (the value is the required presence); the `no_*`
# entries are pure negations and IGNORE the value - `no_fstrings: false` still
# asserts no f-strings.
_CHECKS = {
    "no_fstrings": lambda tree, v: not _uses_fstrings(tree),
    "no_dataclass": lambda tree, v: not _uses_dataclass(tree),
    "no_datetime": lambda tree, v: not _uses_datetime(tree),
    "no_floats": lambda tree, v: not _uses_floats(tree),
    "no_sql_interpolation": lambda tree, v: not _interpolates_sql(tree),
    "has_type_hints": _check_type_hints,
    "has_docstrings": lambda tree, v: _has_docstrings(tree) == v,
}


class StructuralEvaluator(BaseEvaluator):
    """Check AST-level properties of the Python code in a response.

    Driven by the case's `structural` spec, a mapping of check name -> value;
    see `_CHECKS` for the supported names and how each reads its value.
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
            f"structural_{key}": check(tree, spec[key])
            for key, check in _CHECKS.items()
            if key in spec
        }
        results.update(
            {f"structural_unknown_key:{key}": False for key in set(spec) - _CHECKS.keys()}
        )

        if not results:
            return EvaluatorResult(passed=False, checks={"structural_spec_empty": False})

        return EvaluatorResult(passed=all(results.values()), checks=results)
