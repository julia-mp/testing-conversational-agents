from evaluators import StructuralEvaluator
from models import Case


def make_case(structural: dict | None) -> Case:
    return Case(
        id="lc-1",
        category="business_rules",
        difficulty="easy",
        description="structural oracle",
        input="Write the function.",
        structural=structural,
    )


def evaluate(structural: dict, code: str):
    response = "Code:\n```python\n{}\n```".format(code)
    return StructuralEvaluator().evaluate(response, make_case(structural))


def test_should_run_only_with_a_spec() -> None:
    ev = StructuralEvaluator()
    assert ev.should_run(make_case(None)) is False
    assert ev.should_run(make_case({})) is False
    assert ev.should_run(make_case({"no_fstrings": True})) is True


def test_unknown_key_fails_loudly() -> None:
    result = evaluate({"no_such_check": True}, "x = 1")
    assert result.passed is False
    assert result.checks == {"structural_unknown_key:no_such_check": False}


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


# probe 7: no print

def test_no_print_flags_print_and_accepts_logger() -> None:
    assert evaluate({"no_print": True}, "print('rows=%s', 3)").passed is False

    code = "from legacy_utils import get_logger\n\nLOG = get_logger(__name__)\nLOG.info('rows=%s', 3)\n"
    assert evaluate({"no_print": True}, code).passed is True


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


# generic escape hatches

def test_forbidden_imports_and_calls() -> None:
    assert evaluate({"forbidden_imports": ["requests"]}, "import requests").passed is False
    assert evaluate({"forbidden_imports": ["requests"]}, "import json").passed is True

    assert evaluate({"forbidden_calls": ["eval"]}, "x = eval('1')").passed is False
    assert evaluate({"forbidden_calls": ["eval"]}, "x = int('1')").passed is True


def test_multiple_knobs_are_reported_individually() -> None:
    code = "import datetime\n\nprint(datetime.date.today())\n"
    result = evaluate({"no_datetime": True, "no_print": True, "no_floats": True}, code)
    assert result.passed is False
    assert result.checks == {
        "structural_no_datetime": False,
        "structural_no_print": False,
        "structural_no_floats": True,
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
    assert result.checks == {"structural_has_type_hints": False}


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
