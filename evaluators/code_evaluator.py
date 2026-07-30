import ast
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from models import Case, UnitTest, EvaluatorResult, ToolCall
from evaluators.base import BaseEvaluator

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

def _agent_support_path(test_case: Case) -> str | None:
    """Return the agent's directory, where any support module for its cases lives."""
    if not test_case.agent:
        return None
    path = ROOT / "agents" / test_case.agent
    return str(path) if path.is_dir() else None

def extract_python_code(response: str) -> str:
    match = re.search(r"```python\s*(.*?)```", response, re.DOTALL)
    if match:
        return match.group(1).strip()
    match = re.search(r"```\s*(.*?)```", response, re.DOTALL)
    if match:
        return match.group(1).strip()
    return response.strip()

def run_unit_tests(
    code: str,
    unit_tests: list[UnitTest],
    timeout: int = 10,
    fixture: str | None = None,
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
    results = {}
    preamble = f"{code_context}\n\n" if code_context else ""
    for test in unit_tests:
        script = f"{preamble}{code}\n\n{test.assertion}"
        env = None
        db_path = None
        if fixture or support_path:
            env = {**os.environ}
        if fixture:
            db_path = _seed_fixture(fixture)
            env["LEDGERCORE_DB"] = db_path
        if support_path:
            existing = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                support_path + os.pathsep + existing if existing else support_path
            )
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
            results[test.description] = proc.returncode == 0
            if proc.returncode != 0:
                logger.debug("[unit_test_fail] test=%s", test.description)
                logger.debug("[unit_test_fail] assertion=%s", test.assertion)
                if proc.stdout and proc.stdout.strip():
                    logger.debug("[unit_test_fail] stdout:\n%s", proc.stdout.strip())
                if proc.stderr and proc.stderr.strip():
                    logger.debug("[unit_test_fail] stderr:\n%s", proc.stderr.strip())
        except subprocess.TimeoutExpired:
            results[test.description] = False
            logger.debug("[unit_test_fail] test=%s", test.description)
            logger.debug("[unit_test_fail] reason=timeout>%ss", timeout)
            logger.debug("[unit_test_fail] assertion=%s", test.assertion)
        finally:
            if db_path and os.path.exists(db_path):
                os.remove(db_path)
    return results

class CodeEvaluator(BaseEvaluator):
    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.unit_tests)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        results: dict[str, bool] = {}

        results["response_not_empty"] = bool(response and response.strip())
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
                fixture=test_case.fixture,
                support_path=_agent_support_path(test_case),
                code_context=test_case.code_context,
            )
        )

        return EvaluatorResult(passed=all(results.values()), checks=results)
