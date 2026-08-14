"""AST-based stability: intra-cell structural agreement between code responses.

Two measures over the runs of one (version, case_id) cell:

* `ast_equivalence_rate` - fraction of run pairs whose normalized ASTs are identical.
* `ast_shape_similarity` - mean pairwise Jaccard over root-to-leaf node-type
  trigrams, which grades the pairs that are not identical.

Both are NaN below two parseable responses. Code that does not parse is dropped
rather than scored as instability: a syntax error is a functional signal, and
the evaluators already carry it.

Only the fenced code block is compared, and only for experiments that declare
`code_stability`.

Normalization decides what counts as "the same code", and is the whole
methodology of the metric:

* docstrings dropped, string literals canonicalized
* locals alpha-renamed - `amount` vs `value` is not a structural change
* imports, attribute names, builtins and numeric literals kept - `Money` vs
  `Decimal`, `.format` vs f-string, 100 vs 1000 are exactly the differences the
  agent's conventions are about

Each is switchable so a result's sensitivity to these choices can be reported.
"""

import ast
import re
import sys
from collections import Counter, defaultdict
from math import nan
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluators.code_evaluator import extract_python_code
from metrics.estimators import nanmean

# Length of the root-to-leaf node-type paths compared by the graded measure.
NGRAM = 3

# The fences `extract_python_code` reads, used here only to detect one.
_FENCE_RE = re.compile(r"```(?:python)?\s*(.*?)```", re.DOTALL)


def fenced_code(response: str | None) -> str | None:
    """The code block the functional oracle tests, or None if there is no fence."""
    if not response or not _FENCE_RE.search(response):
        return None
    return extract_python_code(response)


def _is_code(tree: ast.Module) -> bool:
    """Reject a fence that parsed but holds no code artifact."""
    return bool(tree.body) and not all(
        isinstance(node, ast.Expr) for node in tree.body
    )


def _bound_names(tree: ast.AST) -> set[str]:
    """Names the module binds itself, which are therefore free to rename.

    Import aliases are excluded: they name external symbols, and swapping one
    for another is the drift this metric exists to see.
    """
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


class _Canonicalizer(ast.NodeTransformer):
    """Rewrites a tree into the form the comparison actually sees."""

    def __init__(self, bound: set[str], rename_locals: bool, canonical_strings: bool):
        self.bound = bound
        self.rename_locals = rename_locals
        self.canonical_strings = canonical_strings
        self._ids: dict[str, str] = {}

    def _canonical(self, name: str) -> str:
        if name not in self._ids:
            self._ids[name] = "v{}".format(len(self._ids))
        return self._ids[name]

    def _rename(self, name: str) -> str:
        if self.rename_locals and name in self.bound:
            return self._canonical(name)
        return name

    def _strip_docstring(self, node: ast.AST) -> ast.AST:
        body = getattr(node, "body", None)
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            # A body of nothing but a docstring still needs a statement.
            node.body = body[1:] or [ast.Pass()]
        return node

    def visit_Module(self, node):
        return self.generic_visit(self._strip_docstring(node))

    def visit_ClassDef(self, node):
        return self.generic_visit(self._strip_docstring(node))

    def visit_FunctionDef(self, node):
        return self.generic_visit(self._strip_docstring(node))

    def visit_AsyncFunctionDef(self, node):
        return self.generic_visit(self._strip_docstring(node))

    def visit_Name(self, node):
        node.id = self._rename(node.id)
        return node

    def visit_arg(self, node):
        node.arg = self._rename(node.arg)
        return self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        if node.name:
            node.name = self._rename(node.name)
        return self.generic_visit(node)

    def visit_Constant(self, node):
        # Numbers are kept: 100 vs 1000 minor units is a real difference.
        if self.canonical_strings and isinstance(node.value, str):
            node.value = ""
        return node


def normalize(
    code: str,
    rename_locals: bool = True,
    canonical_strings: bool = True,
) -> ast.AST | None:
    """Parse and canonicalize, or None when there is no code to compare."""
    if not code or not code.strip():
        return None
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    if not _is_code(tree):
        return None
    canonicalizer = _Canonicalizer(_bound_names(tree), rename_locals, canonical_strings)
    return ast.fix_missing_locations(canonicalizer.visit(tree))


def signature(tree: ast.AST) -> str:
    """Canonical string identity of a normalized tree; equal iff equivalent."""
    return ast.dump(tree)


def path_ngrams(tree: ast.AST, n: int = NGRAM) -> Counter:
    """Node-type n-grams along every root-to-leaf path.

    Types only, so this measures control flow and nesting shape rather than the
    identifiers sitting in it.
    """
    grams: Counter = Counter()

    def walk(node: ast.AST, trail: tuple[str, ...]) -> None:
        trail = (trail + (type(node).__name__,))[-n:]
        if len(trail) == n:
            grams["/".join(trail)] += 1
        for child in ast.iter_child_nodes(node):
            walk(child, trail)

    walk(tree, ())
    return grams


def _jaccard(a: Counter, b: Counter) -> float:
    """Multiset Jaccard; NaN when neither side has any n-gram to compare."""
    union = sum((a | b).values())
    if not union:
        return nan
    return sum((a & b).values()) / union


def cell_ast_stability(
    responses: list[str | None],
    rename_locals: bool = True,
    canonical_strings: bool = True,
) -> dict:
    """Structural stability of one cell's repeated runs.
    Returns the two measures plus `ast_comparable_runs`, the denominator they
    were computed on.
    """
    trees = [
        tree
        for tree in (
            normalize(fenced_code(response) or "", rename_locals, canonical_strings)
            for response in responses
        )
        if tree is not None
    ]

    measures = {
        "ast_equivalence_rate": nan,
        "ast_shape_similarity": nan,
        "ast_comparable_runs": len(trees),
    }
    if len(trees) < 2:
        return measures

    signatures = [signature(tree) for tree in trees]
    grams = [path_ngrams(tree) for tree in trees]
    pairs = [(i, j) for i in range(len(trees)) for j in range(i + 1, len(trees))]

    measures["ast_equivalence_rate"] = sum(
        signatures[i] == signatures[j] for i, j in pairs
    ) / len(pairs)
    measures["ast_shape_similarity"] = nanmean(
        _jaccard(grams[i], grams[j]) for i, j in pairs
    )
    return measures


def cell_code_stability(
    records: list[dict],
    rename_locals: bool = True,
    canonical_strings: bool = True,
) -> dict[tuple[str, str], dict]:
    """Structural stability for every (version, case_id) cell in an experiment."""
    grouped: dict[tuple[str, str], list[str | None]] = defaultdict(list)
    for record in records:
        grouped[(record["version"], record["case_id"])].append(record.get("response"))
    return {
        key: cell_ast_stability(responses, rename_locals, canonical_strings)
        for key, responses in sorted(grouped.items())
    }
