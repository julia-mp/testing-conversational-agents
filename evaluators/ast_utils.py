"""Generic AST queries shared by the code-oriented evaluators.

Nothing here knows what a check, a case or a spec is: each function answers one
structural question about a parsed tree, so the predicates that consume them
stay short enough to read as a sentence.
"""

import ast


def functions(tree: ast.AST) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def nodes_outside(tree: ast.AST, exempt: frozenset[str]) -> list[ast.AST]:
    """Every node of the tree except the functions named in `exempt` and what
    is nested inside them."""
    found: list[ast.AST] = []
    pending = [tree]
    while pending:
        node = pending.pop()
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name in exempt
        ):
            continue
        found.append(node)
        pending.extend(ast.iter_child_nodes(node))
    return found


def bound_names(node: ast.AST) -> set[str]:
    """Names a function binds itself: its parameters and anything it assigns."""
    names = {arg.arg for arg in ast.walk(node) if isinstance(arg, ast.arg)}
    names |= {
        sub.id
        for sub in ast.walk(node)
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store)
    }
    return names


def classes(tree: ast.AST) -> list[ast.ClassDef]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def imported_roots(tree: ast.AST) -> set[str]:
    """Return the top-level module names reached by any import statement."""
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        # Relative imports have no module root to attribute.
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            roots.add(node.module.split(".")[0])
    return roots


def called_names(tree: ast.AST) -> set[str]:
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


def name_of(expr: ast.AST) -> str | None:
    """The trailing identifier of a name or attribute expression: `dataclass`
    and `dataclasses.dataclass` both read as `dataclass`."""
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    return None


def own_decorator_names(node: ast.AST) -> set[str]:
    """The decorators applied to ONE node, ignoring anything nested inside it."""
    names: set[str] = set()
    for dec in getattr(node, "decorator_list", []):
        name = name_of(dec.func if isinstance(dec, ast.Call) else dec)
        if name:
            names.add(name)
    return names


def decorator_names(tree: ast.AST) -> set[str]:
    """Every decorator name applied in the tree; a bare `@dataclass` and a called
    `@dataclass(frozen=True)` both count."""
    names: set[str] = set()
    for node in ast.walk(tree):
        names |= own_decorator_names(node)
    return names


def base_names(node: ast.ClassDef) -> set[str]:
    return {name for name in (name_of(base) for base in node.bases) if name}


def assigns_self_attributes(node: ast.AST) -> bool:
    """True when the body binds at least one `self.<attr>` field."""
    return any(
        isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Name)
        and target.value.id == "self"
        for child in ast.walk(node)
        for target in (
            child.targets if isinstance(child, ast.Assign)
            else [child.target] if isinstance(child, ast.AnnAssign)
            else []
        )
    )


def string_parts(node: ast.AST) -> list[str]:
    """Collect the literal string fragments inside a string-building expression."""
    return [
        sub.value
        for sub in ast.walk(node)
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str)
    ]


def is_interpolation(node: ast.AST) -> bool:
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
