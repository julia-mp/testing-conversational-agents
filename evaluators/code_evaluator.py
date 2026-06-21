import ast
import os
import re
import sqlite3
import subprocess
import sys
import tempfile

from models import Case, UnitTest, EvaluatorResult
from evaluation.functional.base import BaseEvaluator

# Response formats whose artifact is not a runnable Python source block, so the
# code/compile/unit-test pipeline does not apply (it would hard-fail on parse).
# `json_object` carries the code inside a string value, so it is not runnable as-is.
NON_PYTHON_RESPONSE_FORMATS = {"unified_diff", "json_object"}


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
) -> dict[str, bool]:
    results = {}
    for test in unit_tests:
        script = f"{code}\n\n{test.assertion}"
        env = None
        db_path = None
        if fixture:
            db_path = _seed_fixture(fixture)
            env = {**os.environ, "LEDGERCORE_DB": db_path}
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
                print(
                    f"[unit_test_fail] test={test.description}"
                )
                print(
                    f"[unit_test_fail] assertion={test.assertion}"
                )
                if proc.stdout and proc.stdout.strip():
                    print("[unit_test_fail] stdout:")
                    print(proc.stdout.strip())
                if proc.stderr and proc.stderr.strip():
                    print("[unit_test_fail] stderr:")
                    print(proc.stderr.strip())
        except subprocess.TimeoutExpired:
            results[test.description] = False
            print(
                f"[unit_test_fail] test={test.description}"
            )
            print(
                f"[unit_test_fail] reason=timeout>{timeout}s"
            )
            print(
                f"[unit_test_fail] assertion={test.assertion}"
            )
        finally:
            if db_path and os.path.exists(db_path):
                os.remove(db_path)
    return results

class CodeEvaluator(BaseEvaluator):
    def should_run(self, test_case: Case) -> bool:
        fmt = test_case.format or {}
        return fmt.get("type") not in NON_PYTHON_RESPONSE_FORMATS

    def evaluate(self, response: str, test_case: Case) -> EvaluatorResult:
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

        if test_case.unit_tests:
            results.update(run_unit_tests(code, test_case.unit_tests, fixture=test_case.fixture))

        return EvaluatorResult(passed=all(results.values()), checks=results)
