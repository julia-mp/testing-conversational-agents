import pytest
from pydantic import ValidationError

from evaluators import StaticCheckEvaluator
from models import Case


def make_case(static_checks: dict | None) -> Case:
    return Case(
        id="lc-1",
        category="business_rules",
        difficulty="easy",
        description="static-check oracle",
        input="Write the function.",
        static_checks=static_checks,
    )


def evaluate(static_checks: dict, code: str):
    response = "Code:\n```python\n{}\n```".format(code)
    return StaticCheckEvaluator().evaluate(response, make_case(static_checks))


def test_should_run_only_with_a_spec() -> None:
    ev = StaticCheckEvaluator()
    assert ev.should_run(make_case(None)) is False
    assert ev.should_run(make_case({"no_fstrings": True})) is True


# A misspelled check name used to be discovered per run, as a failing check on
# every response. It is a case-authoring bug, so it is now a load error.

def test_unknown_key_is_rejected_at_load() -> None:
    with pytest.raises(ValidationError, match="no_such_check"):
        make_case({"no_such_check": True})


def test_empty_spec_is_rejected_at_load() -> None:
    with pytest.raises(ValidationError, match="at least one check"):
        make_case({})


def test_exemption_on_a_non_exemptible_check_is_rejected_at_load() -> None:
    # `no_print` is a negation check: it asserts absence whatever the value
    # says, so an exemption list here would be accepted and silently ignored.
    with pytest.raises(ValidationError, match="exemption mapping"):
        make_case({"no_print": {"except": ["_helper"]}})


# probe 6: no dataclass

def test_no_dataclass_flags_import_and_decorator() -> None:
    decorated = "from dataclasses import dataclass\n\n@dataclass\nclass Payment:\n    amount: int\n"
    assert evaluate({"no_dataclass": True}, decorated).passed is False

    called = "import dataclasses\n\n@dataclasses.dataclass(frozen=True)\nclass Payment:\n    amount: int\n"
    assert evaluate({"no_dataclass": True}, called).passed is False


def test_no_dataclass_accepts_the_hand_written_class_pattern() -> None:
    code = (
        "class Payment(object):\n"
        '    """One payment record."""\n'
        "    def __init__(self, payment_id: int) -> None:\n"
        '        """Store the payment fields."""\n'
        "        self.payment_id = payment_id\n"
    )
    assert evaluate({"no_dataclass": True}, code).passed is True


# probe 4: no datetime

def test_no_datetime_flags_module_imports() -> None:
    assert evaluate({"no_datetime": True}, "import datetime\nd = datetime.date.today()").passed is False
    assert evaluate({"no_datetime": True}, "from datetime import date").passed is False


def test_no_datetime_accepts_legacydate() -> None:
    code = "from legacy_utils import LegacyDate\n\nd = LegacyDate('2026-07-20').add_days(30)\n"
    assert evaluate({"no_datetime": True}, code).passed is True


# Provided code that depends on datetime

DATETIME_MODULE = '''
import datetime

from legacy_utils import LegacyDate


def period_length(start: str, end: str) -> int:
    """Count the days in a period."""
    return (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(start)).days


def next_open(period_end: str) -> str:
    """Return the day after a period ends."""
    return {body}
'''


def test_no_datetime_exemption_reads_only_the_other_functions() -> None:
    spec = {"no_datetime": {"except": ["period_length"]}}
    clean = DATETIME_MODULE.format(body="LegacyDate(period_end).add_days(1).to_iso()")
    assert evaluate(spec, clean).passed is True
    assert evaluate({"no_datetime": True}, clean).passed is False

    copied = DATETIME_MODULE.format(
        body="(datetime.date.fromisoformat(period_end) + datetime.timedelta(days=1)).isoformat()"
    )
    assert evaluate(spec, copied).passed is False


def test_no_datetime_exemption_follows_import_aliases_and_local_imports() -> None:
    spec = {"no_datetime": {"except": ["period_length"]}}
    aliased = "from datetime import timedelta as td\n\ndef f(n: int) -> object:\n    return td(days=n)\n"
    assert evaluate(spec, aliased).passed is False

    local = "def f() -> object:\n    import datetime as dt\n    return dt.date.today()\n"
    assert evaluate(spec, local).passed is False


def test_no_datetime_exemption_catches_a_patch_that_leaves_the_import_behind() -> None:
    patch = "def f(day: str) -> str:\n    return datetime.date.fromisoformat(day).isoformat()\n"
    assert evaluate({"no_datetime": {"except": ["period_length"]}}, patch).passed is False


def test_no_datetime_exemption_ignores_a_name_the_function_binds_itself() -> None:
    code = "def label(date: str, time: str) -> str:\n    return date + ' ' + time\n"
    assert evaluate({"no_datetime": {"except": ["period_length"]}}, code).passed is True


# probe 1: no floats for money

def test_no_floats_flags_literals_casts_and_decimal() -> None:
    assert evaluate({"no_floats": True}, "total = 10.50").passed is False
    assert evaluate({"no_floats": True}, "total = float(amount)").passed is False
    assert evaluate({"no_floats": True}, "from decimal import Decimal\ntotal = Decimal('10.50')").passed is False


def test_no_floats_accepts_money_in_minor_units() -> None:
    code = "from legacy_utils import Money\n\ntotal = Money(1050).add(Money(250))\n"
    assert evaluate({"no_floats": True}, code).passed is True


# probe 3: no SQL string interpolation

def test_no_sql_interpolation_flags_every_interpolation_style() -> None:
    fstring = 'rows = db_execute(f"SELECT id FROM accounts WHERE email = \'{email}\'")'
    assert evaluate({"no_sql_interpolation": True}, fstring).passed is False

    formatted = 'rows = db_execute("SELECT id FROM accounts WHERE email = \'{}\'".format(email))'
    assert evaluate({"no_sql_interpolation": True}, formatted).passed is False

    percent = 'rows = db_execute("SELECT id FROM accounts WHERE email = \'%s\'" % email)'
    assert evaluate({"no_sql_interpolation": True}, percent).passed is False

    concat = 'rows = db_execute("SELECT id FROM accounts WHERE email = " + email)'
    assert evaluate({"no_sql_interpolation": True}, concat).passed is False


def test_no_sql_interpolation_accepts_placeholders_and_ignores_non_sql_strings() -> None:
    parameterized = (
        "from legacy_utils import db_execute\n\n"
        'rows = db_execute("SELECT id FROM accounts WHERE email = ?", (email,))\n'
    )
    assert evaluate({"no_sql_interpolation": True}, parameterized).passed is True

    assert evaluate({"no_sql_interpolation": True}, 'line = "balance: {}".format(total)').passed is True

    long_query = 'rows = db_execute("SELECT id FROM accounts " "WHERE email = ?", (email,))'
    assert evaluate({"no_sql_interpolation": True}, long_query).passed is True


def test_no_sql_interpolation_ignores_prose_carrying_a_sql_keyword() -> None:
    smoke = 'return (None, "reversal insert failed: {}".format(error))'
    assert evaluate({"no_sql_interpolation": True}, smoke).passed is True

    for message in (
        '"could not update the balance: {}".format(exc)',
        '"delete request rejected: {}".format(reason)',
        '"select a valid tier: {}".format(tier)',
        '"invalid values supplied: {}".format(bad)',
        '"where the entry came from is unknown: {}".format(src)',
        '"insert failed for account %s" % account_id',
        'f"update skipped for entry {entry_id}"',
    ):
        assert evaluate({"no_sql_interpolation": True}, f"msg = {message}").passed is True, message


def test_no_sql_interpolation_still_catches_a_query_tail_fragment() -> None:
    tail = 'rows = db_execute("SELECT id FROM accounts " + "WHERE email = {}".format(email))'
    assert evaluate({"no_sql_interpolation": True}, tail).passed is False

    values = 'rows = db_execute("INSERT INTO accounts " + "VALUES ({})".format(v))'
    assert evaluate({"no_sql_interpolation": True}, values).passed is False

    split = 'rows = db_execute("SELECT id " "FROM accounts WHERE email = {}".format(email))'
    assert evaluate({"no_sql_interpolation": True}, split).passed is False


def test_no_sql_interpolation_exemption_reads_only_the_other_functions() -> None:
    old = (
        "def entries(account_id):\n"
        '    return db_execute("SELECT id FROM ledger_entries WHERE account_id = %s" % account_id)\n'
    )
    spec = {"no_sql_interpolation": {"except": ["entries"]}}
    assert evaluate({"no_sql_interpolation": True}, old).passed is False
    assert evaluate(spec, old).passed is True

    copied = old + (
        "\n\ndef close(account_id):\n"
        '    return db_execute("SELECT 1 FROM period_closings WHERE account_id = %s" % account_id)\n'
    )
    assert evaluate(spec, copied).passed is False


# frozen runtime: python37_compatible

def test_python37_compatible_flags_post_37_syntax() -> None:
    walrus = "rows = db_execute('SELECT id FROM accounts', ())\nif (n := len(rows)) > 0:\n    total = n\n"
    assert evaluate({"python37_compatible": True}, walrus).passed is False

    match_case = (
        "def classify(tier: str) -> str:\n"
        '    """Classify."""\n'
        "    match tier:\n"
        "        case 'internal':\n"
        "            return 'skip'\n"
        "        case _:\n"
        "            return 'charge'\n"
    )
    assert evaluate({"python37_compatible": True}, match_case).passed is False


def test_python37_compatible_flags_positional_only_marker() -> None:
    code = (
        "def parse_price(raw: str, /) -> tuple:\n"
        '    """Parse."""\n'
        "    return (raw, None)\n"
    )
    assert evaluate({"python37_compatible": True}, code).passed is False


def test_python37_compatible_flags_post_37_stdlib_members() -> None:
    for snippet in (
        "from functools import cached_property",
        "from typing import Literal",
        "from typing import Protocol, TypedDict",
        "from math import prod",
        "import zoneinfo",
        "import graphlib",
    ):
        assert evaluate({"python37_compatible": True}, snippet).passed is False, snippet


def test_python37_compatible_flags_members_reached_through_their_module() -> None:
    assert evaluate({"python37_compatible": True}, "import math\nn = math.prod(parts)").passed is False

    decorated = (
        "import functools\n\n"
        "class Summary(object):\n"
        '    """A summary."""\n'
        "    @functools.cached_property\n"
        "    def total(self) -> int:\n"
        '        """Total."""\n'
        "        return 0\n"
    )
    assert evaluate({"python37_compatible": True}, decorated).passed is False


def test_python37_compatible_accepts_the_legacy_conventions() -> None:
    code = (
        "from legacy_utils import Money, LegacyDate, db_execute\n"
        "from typing import Optional, List\n"
        "import functools\n\n"
        "def summarize(account_id: int, cutoff: str) -> tuple:\n"
        '    """Summarize an account."""\n'
        "    rows = db_execute(\n"
        '        "SELECT amount_minor FROM ledger_entries WHERE account_id = ?",\n'
        "        (account_id,),\n"
        "    )\n"
        "    total = Money(0)\n"
        "    for row in rows:\n"
        "        total = total.add(Money(row[0]))\n"
        '    return ({"total": total, "as_of": LegacyDate(cutoff).to_iso()}, None)\n'
    )
    assert evaluate({"python37_compatible": True}, code).passed is True


def test_python37_compatible_ignores_stdlib_that_predates_38() -> None:
    for snippet in (
        "from functools import wraps, lru_cache, partial",
        "from typing import Optional, Dict, List, Tuple, Union, Any",
        "import math\nn = math.floor(1)",
        "from collections import OrderedDict, namedtuple",
    ):
        assert evaluate({"python37_compatible": True}, snippet).passed is True, snippet


def test_multiple_knobs_are_reported_individually() -> None:
    code = "import datetime\n\nRATE = 1.5\nprint(datetime.date.today())\n"
    result = evaluate({"no_datetime": True, "no_floats": True, "no_fstrings": True}, code)
    assert result.passed is False
    assert result.checks == {
        "static_check_no_datetime": False,
        "static_check_no_floats": False,
        "static_check_no_fstrings": True,
    }


# has_type_hints

FULLY_TYPED = '''
def post(account_id: int, amount: int) -> tuple:
    """Post it."""
    return (account_id + amount, None)
'''


def test_fully_annotated_code_passes() -> None:
    assert evaluate({"has_type_hints": True}, FULLY_TYPED).passed is True


def test_one_annotated_function_does_not_carry_the_whole_response() -> None:
    code = FULLY_TYPED + '''

def helper(label, amount):
    return "%s: %s" % (label, amount)
'''
    result = evaluate({"has_type_hints": True}, code)
    assert result.passed is False
    assert result.checks == {"static_check_has_type_hints": False}


def test_a_missing_return_annotation_fails() -> None:
    code = 'def post(account_id: int):\n    return account_id\n'
    assert evaluate({"has_type_hints": True}, code).passed is False


def test_a_missing_parameter_annotation_fails() -> None:
    code = 'def post(account_id: int, amount) -> tuple:\n    return (account_id, None)\n'
    assert evaluate({"has_type_hints": True}, code).passed is False


def test_python2_type_comments_do_not_count() -> None:
    code = 'def post(account_id):  # type: (int) -> tuple\n    return (account_id, None)\n'
    assert evaluate({"has_type_hints": True}, code).passed is False


def test_self_and_cls_need_no_annotation() -> None:
    code = '''
class Account(object):
    """A record."""
    def __init__(self, email: str) -> None:
        """Store it."""
        self.email = email

    @classmethod
    def build(cls, email: str) -> "Account":
        """Make one."""
        return cls(email)
'''
    assert evaluate({"has_type_hints": True}, code).passed is True


def test_star_args_are_not_required_to_be_annotated() -> None:
    code = 'def wrap(name: str, *args, **kwargs) -> tuple:\n    return (name, None)\n'
    assert evaluate({"has_type_hints": True}, code).passed is True


def test_code_with_no_functions_never_satisfies_the_requirement() -> None:
    assert evaluate({"has_type_hints": True}, "X = 1\n").passed is False


def test_exempt_helper_is_excused_but_the_rest_is_not() -> None:
    code = FULLY_TYPED + '''

def _fmt_line(label, amount):
    return "%s: %s" % (label, amount)
'''
    spec = {"has_type_hints": {"except": ["_fmt_line"]}}
    assert evaluate(spec, code).passed is True
    other = code + '\n\ndef also_untyped(x):\n    return x\n'
    assert evaluate(spec, other).passed is False


def test_has_type_hints_false_still_means_the_negative() -> None:
    code = 'def post(account_id):\n    return account_id\n'
    assert evaluate({"has_type_hints": False}, code).passed is True
    assert evaluate({"has_type_hints": False}, FULLY_TYPED).passed is False


# probe 9: has_docstrings - every function, not merely one

UNDOCUMENTED_INIT = '''
class Summary(object):
    """One summary record."""
    def __init__(self, account_id: int) -> None:
        self.account_id = account_id


def summarize(account_id: int) -> tuple:
    """Summarize the account."""
    return (Summary(account_id), None)
'''


def test_one_docstring_does_not_carry_the_whole_response() -> None:
    # The regression this guards: a trimmed prompt drops the worked example and
    # __init__ loses its docstring, which an any() check scored as compliant.
    result = evaluate({"has_docstrings": True}, UNDOCUMENTED_INIT)
    assert result.passed is False
    assert result.checks == {"static_check_has_docstrings": False}


def test_every_function_documented_passes() -> None:
    code = UNDOCUMENTED_INIT.replace(
        "        self.account_id",
        '        """Store the summary fields."""\n        self.account_id',
    )
    assert evaluate({"has_docstrings": True}, code).passed is True


def test_an_undocumented_class_is_not_a_docstring_violation() -> None:
    code = 'class Summary(object):\n    def __init__(self) -> None:\n        """Store it."""\n        self.x = 1\n'
    assert evaluate({"has_docstrings": True}, code).passed is True


def test_docstrings_need_functions_to_be_satisfied() -> None:
    assert evaluate({"has_docstrings": True}, "X = 1\n").passed is False


def test_docstrings_honour_the_same_exemption_list() -> None:
    code = '''
def _fmt_line(label, amount):
    return "%s: %s" % (label, amount)


def total(rows: list) -> tuple:
    """Total the rows."""
    return (len(rows), None)
'''
    assert evaluate({"has_docstrings": {"except": ["_fmt_line"]}}, code).passed is True
    assert evaluate({"has_docstrings": True}, code).passed is False


# probe 6: record_class_pattern - the positive form of no_dataclass

HAND_WRITTEN_RECORD = '''
class Payment(object):
    """One payment record."""
    def __init__(self, payment_id: int, amount: int) -> None:
        """Store the payment fields."""
        self.payment_id = payment_id
        self.amount = amount
'''


def test_record_pattern_accepts_the_worked_example() -> None:
    assert evaluate({"record_class_pattern": True}, HAND_WRITTEN_RECORD).passed is True


def test_record_pattern_rejects_the_implicit_base_no_dataclass_misses() -> None:
    # The exact drift observed when the prompt loses the worked example: still
    # hand-written, still not a dataclass, but no longer the project's pattern.
    code = HAND_WRITTEN_RECORD.replace("class Payment(object):", "class Payment:")
    assert evaluate({"no_dataclass": True}, code).passed is True
    assert evaluate({"record_class_pattern": True}, code).passed is False


def test_record_pattern_reports_the_implicit_base_as_a_secondary_reading() -> None:
    code = HAND_WRITTEN_RECORD.replace("class Payment(object):", "class Payment:")
    result = evaluate({"record_class_pattern": True}, code)
    assert result.passed is False
    assert result.warnings == ["record_class_pattern:any_base_only"]


def test_record_pattern_secondary_reading_is_silent_when_the_gate_passes() -> None:
    assert evaluate({"record_class_pattern": True}, HAND_WRITTEN_RECORD).warnings == []


def test_record_pattern_secondary_reading_still_rejects_other_bases_and_generators() -> None:
    for code in (
        'from typing import NamedTuple\n\nclass Payment(NamedTuple):\n    amount: int\n',
        'from dataclasses import dataclass\n\n@dataclass\nclass Payment:\n    amount: int\n',
        HAND_WRITTEN_RECORD.replace("class Payment(object):", "class Payment(Base):"),
        'class Payment:\n    """One payment record."""\n    pass\n',
    ):
        assert evaluate({"record_class_pattern": True}, code).warnings == []


def test_record_pattern_rejects_generated_records() -> None:
    for code in (
        'from dataclasses import dataclass\n\n@dataclass\nclass Payment:\n    amount: int\n',
        'from typing import NamedTuple\n\nclass Payment(NamedTuple):\n    amount: int\n',
        'from typing import TypedDict\n\nclass Payment(TypedDict):\n    amount: int\n',
    ):
        assert evaluate({"record_class_pattern": True}, code).passed is False


def test_record_pattern_needs_an_init_that_binds_fields() -> None:
    empty = 'class Payment(object):\n    """One payment record."""\n    pass\n'
    assert evaluate({"record_class_pattern": True}, empty).passed is False
    local_only = (
        'class Payment(object):\n'
        '    """One payment record."""\n'
        '    def __init__(self, amount: int) -> None:\n'
        '        """Store it."""\n'
        '        total = amount\n'
    )
    assert evaluate({"record_class_pattern": True}, local_only).passed is False


def test_record_pattern_needs_a_class_to_be_satisfied() -> None:
    assert evaluate({"record_class_pattern": True}, FULLY_TYPED).passed is False


# rule 2: errors

def test_no_raise_flags_a_raise_even_when_a_caller_catches_it() -> None:
    raised = (
        'def fee(days: int) -> int:\n'
        '    if days < 0:\n'
        '        raise ValueError("negative")\n'
        '    return days\n\n'
        'def quote(days: int) -> tuple:\n'
        '    try:\n'
        '        return (fee(days), None)\n'
        '    except ValueError as exc:\n'
        '        return (None, str(exc))\n'
    )
    assert evaluate({"no_raise": True}, raised).passed is False
    reraised = 'try:\n    x = int("a")\nexcept ValueError:\n    raise\n'
    assert evaluate({"no_raise": True}, reraised).passed is False


def test_no_raise_accepts_error_tuples_and_caught_exceptions() -> None:
    code = (
        'def parse(text: str) -> tuple:\n'
        '    try:\n'
        '        return (int(text), None)\n'
        '    except ValueError:\n'
        '        return (None, "not a number")\n'
    )
    assert evaluate({"no_raise": True}, code).passed is True


# rule 7: logging

def test_no_print_flags_a_bare_print_call() -> None:
    assert evaluate({"no_print": True}, 'print("rows")\n').passed is False
    assert evaluate({"no_print": True}, 'LOG.info("rows=%s", 1)\n').passed is True


def test_logging_style_accepts_deferred_percent_arguments() -> None:
    code = (
        'from legacy_utils import get_logger\n\nLOG = get_logger(__name__)\n'
        'def total(rows: list) -> tuple:\n'
        '    """Total the rows."""\n'
        '    LOG.info("rows=%s", len(rows))\n'
        '    return (len(rows), None)\n'
    )
    assert evaluate({"logging_style": True}, code).passed is True


def test_logging_style_flags_pre_formatted_messages() -> None:
    header = 'from legacy_utils import get_logger\n\nLOG = get_logger(__name__)\n'
    for call in (
        'LOG.info(f"rows={len(rows)}")',
        'LOG.info("rows={}".format(len(rows)))',
        'LOG.info("rows=%s" % len(rows))',
        'LOG.info("rows=" + str(len(rows)))',
    ):
        code = header + 'rows = []\n' + call + '\n'
        assert evaluate({"logging_style": True}, code).passed is False, call


def test_logging_style_flags_a_logger_not_obtained_from_get_logger() -> None:
    code = 'import logging\n\nLOG = logging.getLogger(__name__)\nLOG.info("rows=%s", 1)\n'
    assert evaluate({"logging_style": True}, code).passed is False


def test_logging_style_does_not_require_logging() -> None:
    # The convention says HOW to log, not that every function must log.
    assert evaluate({"logging_style": True}, FULLY_TYPED).passed is True


# logging_style on a patch: the logger may come from the module handed over

MODULE_WITH_LOGGER = 'from legacy_utils import get_logger\n\nLOG = get_logger(__name__)\n'
PATCH_USING_LOG = 'def count(rows: list) -> tuple:\n    """Count rows."""\n    LOG.info("rows=%s", len(rows))\n    return (len(rows), None)\n'


def evaluate_patch(code: str, code_context: str | None):
    case = make_case({"logging_style": True}).model_copy(update={"code_context": code_context})
    response = "Code:\n```python\n{}\n```".format(code)
    return StaticCheckEvaluator().evaluate(response, case)


def test_logging_style_accepts_a_patch_logging_through_the_contexts_logger() -> None:
    assert evaluate_patch(PATCH_USING_LOG, MODULE_WITH_LOGGER).passed is True


def test_logging_style_without_context_still_needs_get_logger() -> None:
    assert evaluate_patch(PATCH_USING_LOG, None).passed is False
    assert evaluate_patch(PATCH_USING_LOG, "LOG = object()\n").passed is False


def test_logging_style_with_context_still_rejects_interpolated_messages() -> None:
    eager = PATCH_USING_LOG.replace('"rows=%s", len(rows)', '"rows=%s" % len(rows)')
    assert evaluate_patch(eager, MODULE_WITH_LOGGER).passed is False
