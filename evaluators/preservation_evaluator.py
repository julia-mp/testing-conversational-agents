"""
Compares each name in the case's `preserve` list between the original code 
and the response, as ASTs. The AST ignores comments, blank lines and quoting,
so reformatting is not a change; it does see an added docstring, added type hints,
a renamed variable or a rewritten body, which is what "change only what the request
requires" is about.
"""

import ast
import textwrap

from evaluators.base import BaseEvaluator
from evaluators.code_evaluator import extract_code, extract_python_code
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, ToolCall


def indented_block(text: str) -> str:
    """The first Markdown indented code block in `text`, dedented, or ""."""
    block: list[str] = []
    for line in text.splitlines():
        if line.startswith("    ") or (block and not line.strip()):
            block.append(line)
        elif block:
            break
    return textwrap.dedent("\n".join(block)).strip()


def original_source(test_case: Case) -> str:
    """The code the agent was given, from the first place a case can carry it.

    `code_context`, else the last scripted assistant draft, else the code block
    pasted into the request. The last is read rather than moved into
    `code_context`, because `code_context` also runs before the response, which
    would hide a deleted definition from the unit tests.
    """
    if test_case.code_context:
        return test_case.code_context
    drafts = [turn for turn in test_case.conversation if turn.role == "assistant"]
    if drafts:
        return extract_python_code(drafts[-1].content)
    return indented_block(test_case.input)


def top_level_definitions(tree: ast.Module) -> dict[str, ast.AST]:
    """Top-level functions, classes and simply assigned names, by name."""
    found: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found[node.name] = node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found[target.id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            found[node.target.id] = node
    return found


class PreservationEvaluator(BaseEvaluator):
    """Warn for each `preserve` name the response redefines differently."""

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.preserve)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        if deliverable_missing(response, test_case):
            return EvaluatorResult(passed=True, checks={})

        _, code = extract_code(response, test_case)
        try:
            written = top_level_definitions(ast.parse(code))
        except SyntaxError:
            # Unparseable code is a functional failure the code oracles report
            return EvaluatorResult(passed=True, checks={})

        original = top_level_definitions(ast.parse(original_source(test_case)))
        missing = [name for name in test_case.preserve if name not in original]
        if missing:
            return EvaluatorResult(
                passed=True,
                checks={},
                error="preserve names not in the original: " + ", ".join(missing),
            )

        warnings = [
            f"modified:{name}"
            for name in test_case.preserve
            if name in written
            and ast.dump(written[name]) != ast.dump(original[name])
        ]
        return EvaluatorResult(passed=True, checks={}, warnings=warnings)
