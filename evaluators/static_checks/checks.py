"""The static checks themselves, and the registry that names them.

Every predicate takes a parsed tree and answers one yes/no question about the
code. How a check reads the value it is given in the case spec is declared by
the `Check` wrapper it is registered with.
"""

import ast
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from evaluators.ast_utils import (
    assigns_self_attributes,
    base_names,
    bound_names,
    called_names,
    classes,
    decorator_names,
    functions,
    imported_roots,
    is_interpolation,
    nodes_outside,
    own_decorator_names,
)
from evaluators.static_checks.sql import interpolates_sql
from models import EXEMPTIBLE_CHECKS, StaticCheck, StaticCheckExemption

# annotations and docstrings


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


def has_type_hints(tree: ast.AST, exempt: frozenset[str] = frozenset()) -> bool:
    """True when the code defines at least one function and EVERY function is
    fully annotated - a return annotation plus an annotation on every named
    parameter.

    `exempt` names functions excused from the requirement. It exists for
    debugging/modification cases that hand the agent pre-existing, deliberately
    non-compliant code and then forbid touching it.
    """
    targets = [node for node in functions(tree) if node.name not in exempt]
    if not targets:
        return False
    return all(
        node.returns is not None and _annotated_params(node) for node in targets
    )


def has_docstrings(tree: ast.AST, exempt: frozenset[str] = frozenset()) -> bool:
    """True when the code defines at least one function and EVERY function
    carries a docstring.

    Scoped to functions because that is what the convention says ("every
    function has a one-line docstring"); an undocumented class is not counted
    as a violation. `exempt` works as it does for `has_type_hints`.
    """
    targets = [node for node in functions(tree) if node.name not in exempt]
    if not targets:
        return False
    return all(ast.get_docstring(node) for node in targets)


# forbidden constructs and imports


def uses_fstrings(tree: ast.AST) -> bool:
    return any(isinstance(node, ast.JoinedStr) for node in ast.walk(tree))


def uses_dataclass(tree: ast.AST) -> bool:
    return "dataclasses" in imported_roots(tree) or "dataclass" in decorator_names(tree)


_DATETIME_ROOTS = frozenset({"datetime", "date", "time", "calendar"})


def _datetime_names(tree: ast.AST) -> set[str]:
    """Names that reach a datetime module: the roots themselves, plus whatever
    an import in the tree binds them or their members to."""
    names = set(_DATETIME_ROOTS)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(
                alias.asname
                for alias in node.names
                if alias.asname and alias.name.split(".")[0] in _DATETIME_ROOTS
            )
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            if node.module.split(".")[0] in _DATETIME_ROOTS:
                names.update(alias.asname or alias.name for alias in node.names)
    return names


def uses_datetime(tree: ast.AST, exempt: frozenset[str] = frozenset()) -> bool:
    """True if the code imports a datetime module.

    With `exempt`, the provided code is allowed to depend on datetime, so a
    module-level import no longer counts: what counts is code outside the
    exempt functions that reads a datetime name or imports one locally.
    """
    if not exempt:
        return bool(imported_roots(tree) & _DATETIME_ROOTS)
    watched = _datetime_names(tree)
    for scope in tree.body:
        if isinstance(scope, (ast.Import, ast.ImportFrom)):
            continue
        is_function = isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef))
        if is_function and scope.name in exempt:
            continue
        if imported_roots(scope) & _DATETIME_ROOTS:
            return True
        unbound = watched - bound_names(scope) if is_function else watched
        if any(
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id in unbound
            for node in nodes_outside(scope, exempt)
        ):
            return True
    return False


def uses_floats(tree: ast.AST) -> bool:
    """True if the code introduces a float literal, a float() cast, or a Decimal."""
    if any(
        isinstance(node, ast.Constant) and isinstance(node.value, float)
        for node in ast.walk(tree)
    ):
        return True
    if "decimal" in imported_roots(tree):
        return True
    return bool(called_names(tree) & {"float", "Decimal"})


def uses_raise(tree: ast.AST) -> bool:
    """True when the code raises anywhere, a bare re-raise included."""
    return any(isinstance(node, ast.Raise) for node in ast.walk(tree))


def uses_print(tree: ast.AST) -> bool:
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
        for node in ast.walk(tree)
    )


# frozen runtime (Python 3.7)

_POST_37_SYNTAX: tuple[type[ast.AST], ...] = (
    ast.NamedExpr,  # walrus, 3.8
    ast.Match,  # match/case, 3.10
)

# Names added to the stdlib after 3.7, keyed by the module that exports them
_POST_37_MEMBERS: dict[str, frozenset[str]] = {
    "functools": frozenset({"cached_property"}),  # 3.8
    "typing": frozenset(
        {
            "Literal",  # 3.8
            "Protocol",  # 3.8
            "TypedDict",  # 3.8
            "Final",  # 3.8
            "get_origin",  # 3.8
            "get_args",  # 3.8
            "Annotated",  # 3.9
            "ParamSpec",  # 3.10
            "TypeAlias",  # 3.10
            "TypeGuard",  # 3.10
            "Self",  # 3.11
        }
    ),
    "math": frozenset({"prod", "isqrt", "lcm"}),  # 3.8 / 3.9
    "graphlib": frozenset(),  # whole module is 3.9
    "zoneinfo": frozenset(),  # whole module is 3.9
    "tomllib": frozenset(),  # whole module is 3.11
}

# Modules that did not exist at all on 3.7.
_POST_37_MODULES = frozenset(
    name for name, members in _POST_37_MEMBERS.items() if not members
)


def _positional_only_params(tree: ast.AST) -> bool:
    """True when any signature uses the `/` positional-only marker (3.8)."""
    return any(node.args.posonlyargs for node in functions(tree))


def _post_37_imports(tree: ast.AST) -> bool:
    """True when an import reaches a module or member newer than 3.7."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(
                alias.name.split(".")[0] in _POST_37_MODULES for alias in node.names
            ):
                return True
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            root = node.module.split(".")[0]
            if root in _POST_37_MODULES:
                return True
            if any(alias.name in _POST_37_MEMBERS.get(root, frozenset()) for alias in node.names):
                return True
    return False


def _post_37_attributes(tree: ast.AST) -> bool:
    """True when a post-3.7 member is reached through its module"""
    watched = frozenset().union(*_POST_37_MEMBERS.values())
    return any(
        isinstance(node, ast.Attribute) and node.attr in watched
        for node in ast.walk(tree)
    ) or bool(decorator_names(tree) & watched)


def uses_post_37_features(tree: ast.AST) -> bool:
    """True when the code uses syntax or stdlib newer than the frozen 3.7 runtime."""
    if any(isinstance(node, _POST_37_SYNTAX) for node in ast.walk(tree)):
        return True
    if _positional_only_params(tree):
        return True
    return _post_37_imports(tree) or _post_37_attributes(tree)


# hand-written record pattern

# Decorators that GENERATE a record type instead of hand-writing one
_GENERATED_RECORD_DECORATORS = frozenset({"dataclass", "attrs", "attr", "define"})


def _is_hand_written_record(node: ast.ClassDef, any_base: bool = False) -> bool:
    """True when one class matches the worked example: `class X(object)` with an
    `__init__` that assigns the fields, and no generated-record base/decorator.
    `any_base` also accepts `class X:`, identical on Python 3.
    """
    if own_decorator_names(node) & _GENERATED_RECORD_DECORATORS:
        return False
    bases = base_names(node)
    if not (bases <= {"object"} if any_base else bases == {"object"}):
        return False
    init = next(
        (
            child
            for child in node.body
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            and child.name == "__init__"
        ),
        None,
    )
    return init is not None and assigns_self_attributes(init)


def follows_record_pattern(tree: ast.AST, any_base: bool = False) -> bool:
    """True when the code defines at least one class and EVERY class follows the
    hand-written record pattern.
    """
    defined = classes(tree)
    if not defined:
        return False
    return all(_is_hand_written_record(node, any_base) for node in defined)


# logging style

# Method names that mean "this call emits a log record".
_LOG_METHODS = frozenset(
    {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}
)


def _log_calls(tree: ast.AST) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _LOG_METHODS
    ]


def logs_percent_style(tree: ast.AST, logger_in_scope: bool = False) -> bool:
    """True when the code either does not log at all, or logs only through a
    `get_logger` logger with %-style deferred arguments.

    `logger_in_scope` says the module the code patches already creates its
    logger with `get_logger`, so a patch-shaped answer that logs through it
    without restating the module-level `LOG = get_logger(...)` still complies.
    """
    calls = _log_calls(tree)
    if not calls:
        return True
    if not logger_in_scope and "get_logger" not in called_names(tree):
        return False
    return not any(call.args and is_interpolation(call.args[0]) for call in calls)


# registry

Mode = Literal["negation", "equality", "exemptible", "exemptible_negation"]


@dataclass(frozen=True)
class Check:
    """One static check, paired with how it reads its spec value.

    The modes are the whole value protocol; nothing else in the evaluator
    inspects the spec.
    """

    predicate: Callable[..., bool]
    mode: Mode

    @classmethod
    def negation(cls, predicate: Callable[[ast.AST], bool]) -> "Check":
        """The check asserts the ABSENCE of what the predicate finds, whatever
        the spec value says: `no_fstrings: false` still asserts no f-strings."""
        return cls(predicate, "negation")

    @classmethod
    def equality(cls, predicate: Callable[[ast.AST], bool]) -> "Check":
        """The spec value is the required answer: `logging_style: false` asserts
        the code does NOT follow the style."""
        return cls(predicate, "equality")

    @classmethod
    def exemptible(cls, predicate: Callable[..., bool]) -> "Check":
        """Like `equality`, but the value may instead be a `StaticCheckExemption`
        - `{except: [_helper]}` - whose names are passed to the predicate as the
        ones excused from the requirement."""
        return cls(predicate, "exemptible")

    @classmethod
    def exemptible_negation(cls, predicate: Callable[..., bool]) -> "Check":
        """Like `negation`, but the value may instead be a `StaticCheckExemption`
        whose names are the functions the predicate does not read."""
        return cls(predicate, "exemptible_negation")

    def run(self, tree: ast.AST, value: bool | StaticCheckExemption) -> bool:
        if isinstance(value, StaticCheckExemption):
            found = self.predicate(tree, frozenset(value.excepted))
            return not found if self.mode == "exemptible_negation" else found
        if self.mode in ("negation", "exemptible_negation"):
            return not self.predicate(tree)
        return self.predicate(tree) == value


CHECKS: dict[str, Check] = {
    "no_fstrings": Check.negation(uses_fstrings),
    "no_dataclass": Check.negation(uses_dataclass),
    "no_datetime": Check.exemptible_negation(uses_datetime),
    "no_floats": Check.negation(uses_floats),
    "no_sql_interpolation": Check.exemptible_negation(interpolates_sql),
    "no_raise": Check.negation(uses_raise),
    "no_print": Check.negation(uses_print),
    "python37_compatible": Check.negation(uses_post_37_features),
    "has_type_hints": Check.exemptible(has_type_hints),
    "has_docstrings": Check.exemptible(has_docstrings),
    "record_class_pattern": Check.equality(follows_record_pattern),
    "logging_style": Check.equality(logs_percent_style),
}


assert set(CHECKS) == {c.value for c in StaticCheck}, (
    "CHECKS and StaticCheck have drifted apart"
)
assert {name for name, check in CHECKS.items() if check.mode.startswith("exemptible")} == {
    c.value for c in EXEMPTIBLE_CHECKS
}, "CHECKS and EXEMPTIBLE_CHECKS have drifted apart"
