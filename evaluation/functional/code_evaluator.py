import ast
import re
import subprocess
import sys

from models import Case, UnitTest, EvaluatorResult
from evaluation.functional.base import BaseEvaluator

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
) -> dict[str, bool]:
    results = {}
    for test in unit_tests:
        script = f"{code}\n\n{test.assertion}"
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                timeout=timeout,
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
    return results

class CodeEvaluator(BaseEvaluator):
    def should_run(self, test_case: Case) -> bool:
        return True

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
            results.update(run_unit_tests(code, test_case.unit_tests))

        return EvaluatorResult(passed=all(results.values()), checks=results)
