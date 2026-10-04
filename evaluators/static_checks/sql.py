"""Recognising SQL that was assembled by string interpolation.

Kept apart from the other checks because it is the one heuristic here that
reads *string content* rather than tree shape, so it is the one that can be
wrong about well-formed code. Its false-positive surface (prose that happens to
carry a SQL keyword) is a thing to test on its own.
"""

import ast
import re

from evaluators.ast_utils import is_interpolation, nodes_outside, string_parts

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


def looks_like_sql(text: str) -> bool:
    """True if a string fragment reads as SQL rather than as prose that happens
    to contain a SQL keyword."""
    return bool(_SQL_STATEMENT_RE.search(text) or _SQL_CLAUSE_RE.match(text))


def interpolates_sql(tree: ast.AST, exempt: frozenset[str] = frozenset()) -> bool:
    """True if a SQL-looking string is assembled by interpolation instead of `?` params.

    The functions named in `exempt` are not read.
    """
    for node in nodes_outside(tree, exempt):
        if not is_interpolation(node):
            continue
        parts = string_parts(node)
        if any(looks_like_sql(part) for part in parts) or looks_like_sql(" ".join(parts)):
            return True
    return False
