from evaluation.functional.code_evaluator import (
    CodeEvaluator,
    extract_python_code,
    run_unit_tests,
)
from models.test_case import TestCase, UnitTest


def make_test_case(unit_tests: list[UnitTest] | None = None) -> TestCase:
    return TestCase(
        id="tc-1",
        category="code_generation",
        difficulty="easy",
        description="Simple add function",
        input="Write a function add(a, b)",
        checks={"must_contain": [], "must_not_contain": []},
        unit_tests=unit_tests,
    )


def test_extract_python_code_prefers_python_fence() -> None:
    response = """
Some explanation.
```python
x = 1
print(x)
```
"""
    assert extract_python_code(response) == "x = 1\nprint(x)"


def test_extract_python_code_uses_generic_fence_when_needed() -> None:
    response = """
```
def add(a, b):
    return a + b
```
"""
    assert extract_python_code(response) == "def add(a, b):\n    return a + b"


def test_extract_python_code_returns_raw_when_no_fence() -> None:
    response = "def add(a, b):\n    return a + b"
    assert extract_python_code(response) == response


def test_run_unit_tests_marks_pass_and_fail() -> None:
    code = "def add(a, b):\n    return a + b"
    tests = [
        UnitTest(description="passes", assertion="assert add(1, 2) == 3"),
        UnitTest(description="fails", assertion="assert add(1, 2) == 4"),
    ]

    results = run_unit_tests(code, tests)

    assert results == {"passes": True, "fails": False}


def test_run_unit_tests_timeout_returns_false() -> None:
    code = "while True:\n    pass"
    tests = [UnitTest(description="times out", assertion="assert True")]

    results = run_unit_tests(code, tests, timeout=1)

    assert results == {"times out": False}


def test_code_evaluator_passes_with_valid_solution() -> None:
    response = """
```python
def add(a, b):
    return a + b
```
"""
    test_case = make_test_case(
        [UnitTest(description="add works", assertion="assert add(2, 3) == 5")]
    )

    result = CodeEvaluator().evaluate(response, test_case)

    assert result.passed is True
    assert result.checks["response_not_empty"] is True
    assert result.checks["code_extracted"] is True
    assert result.checks["add works"] is True


def test_code_evaluator_fails_for_empty_response() -> None:
    test_case = make_test_case()

    result = CodeEvaluator().evaluate("   ", test_case)

    assert result.passed is False
    assert result.checks == {"response_not_empty": False}


def test_code_evaluator_fails_when_unit_test_fails() -> None:
    response = """
```python
def add(a, b):
    return a - b
```
"""
    test_case = make_test_case(
        [UnitTest(description="add works", assertion="assert add(2, 3) == 5")]
    )

    result = CodeEvaluator().evaluate(response, test_case)

    assert result.passed is False
    assert result.checks["response_not_empty"] is True
    assert result.checks["code_extracted"] is True
    assert result.checks["add works"] is False
