import pytest
from pydantic import ValidationError

from evaluators.preservation_evaluator import PreservationEvaluator, original_source
from models import Case

ORIGINAL = """def _fmt_line(label, amount):
    return "%s: %s" % (label, amount)


def total(rows: list) -> int:
    \"\"\"Sum the rows.\"\"\"
    return sum(rows)
"""


def make_case(**overrides) -> Case:
    fields = dict(
        id="lc-1",
        category="debugging",
        difficulty="hard",
        description="preservation oracle",
        input="Fix `total`.",
        code_context=ORIGINAL,
        preserve=["_fmt_line"],
    )
    fields.update(overrides)
    return Case(**fields)


def fenced(code: str) -> str:
    return f"Explanation:\nFixed.\n\nCode:\n```python\n{code}\n```"


def evaluate(response: str, case: Case | None = None):
    return PreservationEvaluator().evaluate(response, case or make_case())


def test_unchanged_name_does_not_warn() -> None:
    result = evaluate(fenced(ORIGINAL.replace("sum(rows)", "sum(rows) or 0")))
    assert result.passed and result.warnings == []


def test_reformatting_and_comments_are_not_changes() -> None:
    restyled = ORIGINAL.replace(
        'return "%s: %s" % (label, amount)',
        "# unchanged helper\n    return '%s: %s' % (label, amount)",
    )
    assert evaluate(fenced(restyled)).warnings == []


def test_added_type_hints_warn_but_never_fail() -> None:
    rewritten = ORIGINAL.replace(
        "def _fmt_line(label, amount):", "def _fmt_line(label: str, amount: str) -> str:"
    )
    result = evaluate(fenced(rewritten))
    assert result.passed is True
    assert result.checks == {}
    assert result.warnings == ["modified:_fmt_line"]


# A patch that restates only the function it edits is rule 11 followed
def test_name_absent_from_a_patch_is_not_reported() -> None:
    patch = 'def total(rows: list) -> int:\n    """Sum the rows."""\n    return sum(rows) or 0'
    assert evaluate(fenced(patch)).warnings == []


def test_assigned_constant_is_compared() -> None:
    draft = 'Code:\n```python\nFEES = {"a": 1}\n\n\ndef f() -> int:\n    """F."""\n    return 1\n```'
    case = make_case(
        code_context=None,
        conversation=[
            {"role": "user", "content": "Write f."},
            {"role": "assistant", "content": draft},
        ],
        preserve=["FEES"],
    )
    assert evaluate(fenced('FEES = {"a": 1, "b": 2}'), case).warnings == ["modified:FEES"]


def test_original_can_come_from_the_request_code_block() -> None:
    request = "Fix this:\n\n    def _fmt_line(label, amount):\n        return label\n\nThanks."
    case = make_case(code_context=None, input=request)
    assert original_source(case) == "def _fmt_line(label, amount):\n    return label"


def test_unknown_preserve_name_is_a_case_error() -> None:
    result = evaluate(fenced(ORIGINAL), make_case(preserve=["missing"]))
    assert result.error is not None


def test_preserve_without_any_original_is_rejected_at_load() -> None:
    with pytest.raises(ValidationError, match="preserve needs an original"):
        make_case(code_context=None)
