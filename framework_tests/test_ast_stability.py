from math import isnan

from pytest import approx

from metrics.ast_stability import (
    cell_ast_stability,
    cell_code_stability,
    fenced_code,
    normalize,
    path_ngrams,
    signature,
)

BASE = """
from legacy_utils import Money


def parse_price(price: str) -> tuple:
    \"\"\"Parse a decimal price string into Money.\"\"\"
    try:
        amount = Money.from_str(price)
    except ValueError:
        return (None, "invalid price: {}".format(price))
    return (amount, None)
"""

# Same shape, different local name and docstring wording.
RENAMED = """
from legacy_utils import Money


def parse_price(price: str) -> tuple:
    \"\"\"Convert a price string, returning an error tuple on failure.\"\"\"
    try:
        value = Money.from_str(price)
    except ValueError:
        return (None, "invalid price: {}".format(price))
    return (value, None)
"""

# Different shape: a guard clause and the call inlined into the return.
RESHAPED = """
from legacy_utils import Money


def parse_price(price: str) -> tuple:
    \"\"\"Parse a decimal price string into Money.\"\"\"
    if not price.strip():
        return (None, "empty price")
    try:
        return (Money.from_str(price), None)
    except ValueError:
        return (None, "invalid price: {}".format(price))
"""


def sig(code: str) -> str:
    return signature(normalize(code))


def reply(code: str) -> str:
    """Wrap code in the response envelope the agent's OUTPUT FORMAT mandates."""
    return "Explanation:\nDoes the thing.\n\nCode:\n```python\n{}\n```\n".format(code)


def test_identical_code_is_fully_stable():
    result = cell_ast_stability([reply(BASE)] * 3)
    assert result["ast_equivalence_rate"] == 1.0
    assert result["ast_shape_similarity"] == 1.0
    assert result["ast_comparable_runs"] == 3


def test_renaming_a_local_is_not_structural_drift():
    assert sig(BASE) == sig(RENAMED)


def test_reshaping_the_function_is_structural_drift():
    assert sig(BASE) != sig(RESHAPED)
    result = cell_ast_stability([reply(BASE), reply(RESHAPED)])
    assert result["ast_equivalence_rate"] == 0.0
    assert 0.0 < result["ast_shape_similarity"] < 1.0


def test_equivalence_rate_is_over_pairs_not_runs():
    # BASE/RENAMED agree; both differ from RESHAPED - 1 of 3 pairs.
    result = cell_ast_stability([reply(BASE), reply(RENAMED), reply(RESHAPED)])
    assert result["ast_equivalence_rate"] == approx(1 / 3)
    assert result["ast_comparable_runs"] == 3


def test_convention_swaps_survive_normalization():
    money = "x = Money.from_str(s)"
    decimal = "x = Decimal.from_str(s)"
    assert sig(money) != sig(decimal)

    dot_format = 'msg = "value: {}".format(v)'
    fstring = 'msg = f"value: {v}"'
    assert sig(dot_format) != sig(fstring)


def test_numeric_literals_are_kept():
    assert sig("x = n * 100") != sig("x = n * 1000")


def test_string_wording_is_erased_by_default_and_optional():
    a = 'def f():\n    return (None, "invalid price")\n'
    b = 'def f():\n    return (None, "bad price")\n'
    assert sig(a) == sig(b)
    assert signature(normalize(a, canonical_strings=False)) != signature(
        normalize(b, canonical_strings=False)
    )


def test_unparseable_responses_are_dropped_not_scored():
    broken = reply("def parse_price(price:\n    return")
    result = cell_ast_stability([reply(BASE), reply(BASE), broken])
    assert result["ast_comparable_runs"] == 2
    assert result["ast_equivalence_rate"] == 1.0


def test_below_two_comparable_runs_is_nan():
    result = cell_ast_stability([reply(BASE), "The review found no issues."])
    assert result["ast_comparable_runs"] == 1
    assert isnan(result["ast_equivalence_rate"])
    assert isnan(result["ast_shape_similarity"])


def test_an_unfenced_response_is_not_comparable():
    assert fenced_code(BASE) is None
    result = cell_ast_stability([BASE, BASE])
    assert result["ast_comparable_runs"] == 0
    assert isnan(result["ast_equivalence_rate"])


def test_prose_inside_a_fence_that_parses_is_not_code():
    assert normalize("this is prose, not code") is None
    result = cell_ast_stability([reply("this is prose, not code")] * 2)
    assert result["ast_comparable_runs"] == 0
    assert isnan(result["ast_equivalence_rate"])


def test_empty_responses_do_not_count_as_agreement():
    result = cell_ast_stability(["", None, "   ", reply("")])
    assert result["ast_comparable_runs"] == 0
    assert isnan(result["ast_equivalence_rate"])


def test_code_is_taken_from_the_fence_not_the_prose():
    fenced = "Here is the function:\n\n```python\n" + BASE + "\n```\n\nHope that helps!"
    other = "Sure thing.\n\n```python\n" + BASE + "\n```\n"
    result = cell_ast_stability([fenced, other])
    assert result["ast_equivalence_rate"] == 1.0


def test_cell_code_stability_keys_by_version_and_case():
    records = [
        {"version": "v1", "case_id": "lc_001", "response": reply(BASE)},
        {"version": "v1", "case_id": "lc_001", "response": reply(RENAMED)},
        {"version": "v2", "case_id": "lc_001", "response": reply(BASE)},
        {"version": "v2", "case_id": "lc_001", "response": reply(RESHAPED)},
    ]
    table = cell_code_stability(records)
    assert set(table) == {("v1", "lc_001"), ("v2", "lc_001")}
    assert table[("v1", "lc_001")]["ast_equivalence_rate"] == 1.0
    assert table[("v2", "lc_001")]["ast_equivalence_rate"] == 0.0


def test_only_a_declaring_experiment_gets_the_columns():
    from metrics.aggregate import cell_table

    records = [
        {
            "version": "v1", "model": "m", "prompt": "baseline", "case_id": "lc_001",
            "run_number": i, "category": "simple", "difficulty": "easy",
            "passed": True, "checks": {}, "response": reply(BASE),
        }
        for i in (1, 2)
    ]
    off = cell_table(records, None)
    assert "ast_equivalence_rate" not in off[0]

    on = cell_table(records, None, None, cell_code_stability(records))
    assert on[0]["ast_equivalence_rate"] == 1.0


def test_path_ngrams_describe_shape_not_names():
    grams = path_ngrams(normalize(BASE))
    assert grams["Module/FunctionDef/Try"] == 1
    assert all("price" not in gram and "amount" not in gram for gram in grams)
