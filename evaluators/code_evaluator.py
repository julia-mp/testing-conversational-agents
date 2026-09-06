import ast
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, ToolCall, UnitTest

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
    for pattern in (r"```python\s*(.*?)```", r"```\s*(.*?)```"):
        match = re.search(pattern, response, re.DOTALL)
        if match:
            return match.group(1).strip()
    return response.strip()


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

        code = extract_python_code(response)
        results["code_extracted"] = bool(code)
        if not code:
            return EvaluatorResult(passed=False, checks=results)

        try:
            ast.parse(code)
        except SyntaxError:
            results["code_compiles"] = False
            return EvaluatorResult(passed=False, checks=results)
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
        return EvaluatorResult(passed=all(results.values()), checks=results)
