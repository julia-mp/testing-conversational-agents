from evaluators.code_evaluator import (
    CodeEvaluator,
    count_code_fences,
    extract_python_code,
    run_unit_tests,
)
from models import Case, UnitTest


def make_test_case(
    unit_tests: list[UnitTest] | None = None,
    fixture_sql: str | None = None,
) -> Case:
    return Case(
        id="tc-1",
        category="code_generation",
        difficulty="easy",
        description="Simple add function",
        input="Write a function add(a, b)",
        text_rules={"must_contain": [], "must_not_contain": []},
        unit_tests=unit_tests,
        fixture_sql=fixture_sql,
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


def test_run_unit_tests_seeds_fixture_into_ledgercore_db() -> None:
    # The assertion reads the SQLite DB the fixture is seeded into, reached via
    # the LEDGERCORE_DB env var the runner injects.
    fixture_sql = (
        "CREATE TABLE accounts (id INTEGER, name TEXT);"
        "INSERT INTO accounts VALUES (1, 'alpha');"
    )
    code = (
        "import os, sqlite3\n"
        "conn = sqlite3.connect(os.environ['LEDGERCORE_DB'])\n"
        "rows = conn.execute('SELECT name FROM accounts').fetchall()\n"
        "conn.close()"
    )
    tests = [
        UnitTest(description="reads seeded row", assertion="assert rows == [('alpha',)]")
    ]

    results = run_unit_tests(code, tests, fixture_sql=fixture_sql)

    assert results == {"reads seeded row": True}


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


def test_a_second_code_block_warns_and_the_later_definition_wins() -> None:
    response = """
```python
def add(a, b):
    return a - b
```
Wait, that is wrong. Corrected:
```python
def add(a, b):
    return a + b
```
"""
    test_case = make_test_case(
        [UnitTest(description="add works", assertion="assert add(2, 3) == 5")]
    )

    result = CodeEvaluator().evaluate(response, test_case)

    assert count_code_fences(response) == 2
    assert result.checks["add works"] is True
    assert result.warnings == ["multiple_code_blocks:2"]


def test_an_answer_split_across_python_fences_is_tested_whole() -> None:
    response = """
Change the import:
```python
from math import fsum
```
Then the function:
```python
def total(xs):
    return fsum(xs)
```
"""
    assert extract_python_code(response) == "from math import fsum\n\ndef total(xs):\n    return fsum(xs)"
    test_case = make_test_case(
        [UnitTest(description="total works", assertion="assert total([1.0, 2.0]) == 3.0")]
    )
    assert CodeEvaluator().evaluate(response, test_case).checks["total works"] is True


def test_bare_fences_are_not_joined_to_python_fences() -> None:
    response = "```python\nx = 1\n```\nOutput:\n```\n1\n```"
    assert extract_python_code(response) == "x = 1"


def test_a_single_code_block_does_not_warn() -> None:
    response = "```python\ndef add(a, b):\n    return a + b\n```"
    test_case = make_test_case(
        [UnitTest(description="add works", assertion="assert add(2, 3) == 5")]
    )

    result = CodeEvaluator().evaluate(response, test_case)

    assert result.passed is True
    assert result.warnings == []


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


def test_code_evaluator_fails_for_uncompilable_code() -> None:
    response = """
```python
def add(a, b)
    return a + b
```
"""  # missing colon -> SyntaxError
    test_case = make_test_case(
        [UnitTest(description="never runs", assertion="assert add(2, 3) == 5")]
    )

    result = CodeEvaluator().evaluate(response, test_case)

    assert result.passed is False
    assert result.checks["code_compiles"] is False
    # unit tests are short-circuited before they ever run
    assert "never runs" not in result.checks


def test_code_evaluator_passes_fixture_through_to_unit_tests() -> None:
    response = """
```python
import os, sqlite3

def alpha_name():
    conn = sqlite3.connect(os.environ["LEDGERCORE_DB"])
    try:
        return conn.execute("SELECT name FROM accounts WHERE id = 1").fetchone()[0]
    finally:
        conn.close()
```
"""
    test_case = make_test_case(
        [UnitTest(description="reads seeded db", assertion="assert alpha_name() == 'alpha'")],
        fixture_sql=(
            "CREATE TABLE accounts (id INTEGER, name TEXT);"
            "INSERT INTO accounts VALUES (1, 'alpha');"
        ),
    )

    result = CodeEvaluator().evaluate(response, test_case)

    assert result.passed is True
    assert result.checks["reads seeded db"] is True


def test_run_unit_tests_puts_support_path_on_pythonpath(tmp_path) -> None:
    # A generated solution imports the agent's support module by bare name, so the
    # subprocess only resolves it when support_path is on PYTHONPATH.
    (tmp_path / "support_mod.py").write_text("VALUE = 7\n")
    code = "from support_mod import VALUE\n\ndef get():\n    return VALUE\n"
    tests = [UnitTest(description="imports support module", assertion="assert get() == 7")]

    assert run_unit_tests(code, tests) == {"imports support module": False}
    assert run_unit_tests(code, tests, support_path=str(tmp_path)) == {
        "imports support module": True
    }


def test_code_evaluator_resolves_support_path_from_the_agent_field() -> None:
    # legacy_utils lives in agents/ledgercore/, not at the repo root; without the
    # agent field every LedgerCore unit test fails on ModuleNotFoundError.
    response = """
```python
from legacy_utils import Money

def total() -> Money:
    return Money(1050).add(Money(250))
```
"""
    tests = [UnitTest(description="uses legacy_utils", assertion="assert total().to_str() == '13.00'")]

    without_agent = make_test_case(tests)
    assert CodeEvaluator().evaluate(response, without_agent).checks["uses legacy_utils"] is False

    with_agent = make_test_case(tests)
    with_agent.agent = "ledgercore"
    assert CodeEvaluator().evaluate(response, with_agent).checks["uses legacy_utils"] is True


# code context

MODULE = '''
def post_entry(account_id, amount):
    """Append an entry and report its id."""
    return (account_id + amount, None)
'''

PATCH_ONLY = '''
def reverse_entry(account_id, amount):
    """Cancel an entry by posting its negation."""
    return post_entry(account_id, -amount)
'''

TESTS = [
    UnitTest(
        description="the reversal negates the amount",
        assertion="assert reverse_entry(10, 4) == (6, None)",
    ),
    UnitTest(
        description="public API preserved - post_entry still works",
        assertion="assert post_entry(10, 4) == (14, None)",
    ),
]


def test_a_patch_shaped_answer_fails_without_the_module_context() -> None:
    results = run_unit_tests(PATCH_ONLY, TESTS)
    assert results == {
        "the reversal negates the amount": False,
        "public API preserved - post_entry still works": False,
    }


def test_code_context_lets_a_patch_shaped_answer_run() -> None:
    results = run_unit_tests(PATCH_ONLY, TESTS, code_context=MODULE)
    assert all(results.values())


def test_the_response_shadows_the_context_so_edits_are_what_gets_tested() -> None:
    # an agent that rewrites post_entry is tested on its version, not the
    # original
    broken = PATCH_ONLY + '''

def post_entry(account_id, amount):
    """Append an entry and report its id."""
    return (0, None)
'''
    results = run_unit_tests(broken, TESTS, code_context=MODULE)
    assert results["public API preserved - post_entry still works"] is False


def test_full_module_answers_are_unaffected_by_the_context() -> None:
    results = run_unit_tests(MODULE + PATCH_ONLY, TESTS, code_context=MODULE)
    assert all(results.values())


# Code carried by a declared artifact: a JSON value, or a diff applied to the
# original. The unit tests run what the artifact means.

ADD_TEST = [UnitTest(description="adds", assertion="assert add(2, 3) == 5")]


def make_artifact_case(fmt: dict, code_context: str | None = None) -> Case:
    return Case(
        id="tc-2",
        category="constrained_format",
        difficulty="easy",
        description="artifact-carried code",
        input="Write add(a, b).",
        format=fmt,
        code_context=code_context,
        unit_tests=ADD_TEST,
    )


def test_json_code_key_value_is_run() -> None:
    case = make_artifact_case({"type": "json_object", "code_key": "code"})
    response = '{"explanation": "adds", "code": "def add(a, b):\\n    return a + b"}'
    result = CodeEvaluator().evaluate(response, case)
    assert result.passed and result.checks["code_extracted"] is True


def test_fenced_json_stands_down_instead_of_failing_every_test() -> None:
    case = make_artifact_case({"type": "json_object", "code_key": "code"})
    response = '```json\n{"code": "def add(a, b):\\n    return a + b"}\n```'
    result = CodeEvaluator().evaluate(response, case)
    assert result.passed is True
    assert result.checks == {}
    assert result.warnings == ["no_deliverable:unit_tests"]


def test_diff_is_applied_to_code_context_and_run() -> None:
    case = make_artifact_case(
        {"type": "unified_diff"}, code_context="def add(a, b):\n    return a - b\n"
    )
    response = "--- a.py\n+++ b.py\n@@\n-    return a - b\n+    return a + b\n"
    result = CodeEvaluator().evaluate(response, case)
    assert result.passed and result.checks["diff_applies"] is True


def test_diff_that_does_not_apply_fails_on_its_own_check() -> None:
    case = make_artifact_case(
        {"type": "unified_diff"}, code_context="def add(a, b):\n    return a - b\n"
    )
    response = "--- a.py\n+++ b.py\n@@\n-    return a * b\n+    return a + b\n"
    result = CodeEvaluator().evaluate(response, case)
    assert result.passed is False
    assert result.checks == {"response_not_empty": True, "diff_applies": False}
