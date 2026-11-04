import ast
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from evaluators.base import BaseEvaluator
from evaluators.diff_apply import apply_unified_diff
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, FormatType, ToolCall, UnitTest

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]


def _seed_fixture(fixture_sql: str) -> str:
    """Create a fresh temp SQLite DB seeded with fixture_sql and return its path."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    try:
        conn.executescript(fixture_sql)
        conn.commit()
    finally:
        conn.close()
    return path


def agent_support_path(test_case: Case) -> str | None:
    """Return the agent's directory, where any support module for its cases lives."""
    if not test_case.agent:
        return None
    path = ROOT / "agents" / test_case.agent
    return str(path) if path.is_dir() else None


def extract_python_code(response: str) -> str:
    """The Python source a response carries.

    Every ```python fence, joined in order: when a later fence redefines a name, as
    in a self-correction, the later definition wins at run time. Without a labelled
    fence, the first bare fence; without any fence, the whole response.
    """
    blocks = re.findall(r"```python\s*(.*?)```", response, re.DOTALL)
    if blocks:
        return "\n\n".join(block.strip() for block in blocks)
    match = re.search(r"```\s*(.*?)```", response, re.DOTALL)
    if match:
        return match.group(1).strip()
    return response.strip()


def count_code_fences(response: str) -> int:
    """How many fenced blocks a response carries."""
    return len(re.findall(r"```.*?```", response, re.DOTALL))


def extract_code(response: str, test_case: Case) -> tuple[str, str]:
    """The code a case's oracles should read, and the check that reports getting it.

    Most responses carry code in a fence. A case whose `format` declares another
    artifact carries it differently:

    * `json_object` with `code_key`: the source is that key's string value.
    * `unified_diff`: the source is `code_context` with the diff applied.

    Returns `(check_name, code)`, with `code` empty when there is none.
    """
    spec = test_case.format
    if spec is not None and spec.type is FormatType.JSON_OBJECT and spec.code_key:
        try:
            value = json.loads(response).get(spec.code_key)
        except (json.JSONDecodeError, ValueError, AttributeError):
            value = None
        return "code_extracted", value.strip() if isinstance(value, str) else ""
    if spec is not None and spec.type is FormatType.UNIFIED_DIFF and test_case.code_context:
        patched = apply_unified_diff(test_case.code_context, response)
        return "diff_applies", patched or ""
    return "code_extracted", extract_python_code(response)


def run_unit_tests(
    code: str,
    unit_tests: list[UnitTest],
    timeout: int = 10,
    fixture_sql: str | None = None,
    support_path: str | None = None,
    code_context: str | None = None,
) -> dict[str, bool]:
    """Run each assertion against `code` in a fresh subprocess.

    `support_path` is prepended to PYTHONPATH so an agent's support module (e.g.
    LedgerCore's `legacy_utils`) is importable by the generated code, which the
    system prompt tells the model to import by bare name.

    `code_context` is the pre-existing module source for modification cases, run
    before the response so a patch-shaped answer resolves the symbols it did not
    restate. The response comes second and therefore wins on redefinition: what
    the agent actually wrote is always what gets tested.
    """
    env = {**os.environ}
    if support_path:
        env["PYTHONPATH"] = os.pathsep.join(
            p for p in (support_path, env.get("PYTHONPATH")) if p
        )

    preamble = f"{code_context}\n\n" if code_context else ""
    results: dict[str, bool] = {}
    for test in unit_tests:
        db_path = _seed_fixture(fixture_sql) if fixture_sql else None
        if db_path:
            env["LEDGERCORE_DB"] = db_path
        try:
            proc = subprocess.run(
                [sys.executable, "-c", f"{preamble}{code}\n\n{test.assertion}"],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
            results[test.description] = proc.returncode == 0
            if proc.returncode != 0:
                logger.debug(
                    "[unit_test_fail] test=%s\nassertion=%s\nstdout:\n%s\nstderr:\n%s",
                    test.description, test.assertion, proc.stdout, proc.stderr,
                )
        except subprocess.TimeoutExpired:
            results[test.description] = False
            logger.debug(
                "[unit_test_fail] test=%s\nassertion=%s\nreason=timeout>%ss",
                test.description, test.assertion, timeout,
            )
        finally:
            if db_path:
                os.remove(db_path)
    return results


class CodeEvaluator(BaseEvaluator):
    """Run the case's unit tests against the Python code in a response."""

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.unit_tests)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        results = {"response_not_empty": bool(response and response.strip())}
        if not results["response_not_empty"]:
            return EvaluatorResult(passed=False, checks=results)

        if deliverable_missing(response, test_case):
            return EvaluatorResult(
                passed=True, checks={}, warnings=["no_deliverable:unit_tests"]
            )

        check_name, code = extract_code(response, test_case)
        results[check_name] = bool(code)
        if not code:
            return EvaluatorResult(passed=False, checks=results)

        warnings = []
        fences = count_code_fences(response)
        if fences > 1 and (test_case.format is None or test_case.format.type is None):
            warnings.append(f"multiple_code_blocks:{fences}")

        try:
            ast.parse(code)
        except SyntaxError:
            results["code_compiles"] = False
            return EvaluatorResult(passed=False, checks=results, warnings=warnings)
        results["code_compiles"] = True

        results.update(
            run_unit_tests(
                code,
                test_case.unit_tests,
                fixture_sql=test_case.fixture_sql,
                support_path=agent_support_path(test_case),
                code_context=test_case.code_context,
            )
        )
        return EvaluatorResult(passed=all(results.values()), checks=results, warnings=warnings)
