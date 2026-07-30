from math import isnan

from pytest import approx

from metrics.estimators import (
    _cell_key,
    calculate_pass_at_k,
    calculate_pass_rate,
    pass_at_k_estimate,
    pass_at_k_support,
)


def make_rows(cells: dict[str, list[bool]]) -> list[dict]:
    """Build evaluation rows from {case_id: [passed per run]}.

    One configuration (model/prompt) throughout, so each case is exactly one
    (case, configuration) cell - the unit pass@k estimates over.
    """
    return [
        {
            "case_id": case_id,
            "model": "m",
            "prompt": "baseline",
            "version": "v",
            "run_number": i + 1,
            "passed": passed,
            "status": "pass" if passed else "fail",
            "checks": {},
        }
        for case_id, runs in cells.items()
        for i, passed in enumerate(runs)
    ]


def test_estimator_matches_chen_et_al_values() -> None:
    # n=5, c successes: 1 - C(5-c, k) / C(5, k)
    assert pass_at_k_estimate(5, 0, 3) == approx(0.0)
    assert pass_at_k_estimate(5, 1, 3) == approx(0.6)
    assert pass_at_k_estimate(5, 2, 3) == approx(0.9)
    assert pass_at_k_estimate(5, 3, 3) == approx(1.0)
    assert pass_at_k_estimate(5, 5, 5) == approx(1.0)


def test_pass_at_1_equals_empirical_rate() -> None:
    for c in range(6):
        assert pass_at_k_estimate(5, c, 1) == approx(c / 5)


def test_estimator_is_nan_when_k_exceeds_n() -> None:
    # Undefined, not 1.0: an all-fail n=3 cell must never report pass@5 = 100%.
    assert isnan(pass_at_k_estimate(3, 0, 5))
    assert isnan(pass_at_k_estimate(3, 3, 5))
    assert isnan(pass_at_k_estimate(1, 0, 3))


def test_short_cells_are_excluded_not_counted_as_passes() -> None:
    # lc_001 has 5 runs (c=0 -> pass@5 = 0.0); lc_002 is short and cannot
    # support k=5, so the mean is 0.0 over one cell, not 0.5 over two.
    rows = make_rows({"lc_001": [False] * 5, "lc_002": [False] * 3})
    assert calculate_pass_at_k(rows, 5) == 0.0
    assert pass_at_k_support(rows, 5) == (1, 2)
    # k=3 is supported by both cells.
    assert pass_at_k_support(rows, 3) == (2, 2)


def test_pass_at_k_is_nan_when_no_cell_supports_k() -> None:
    rows = make_rows({"lc_001": [True] * 3, "lc_002": [False] * 3})
    assert isnan(calculate_pass_at_k(rows, 5))
    assert pass_at_k_support(rows, 5) == (0, 2)


def test_version_separates_cells_that_share_a_model_and_prompt() -> None:
    # Two configurations differing only outside (model, prompt) - a max_tokens
    # change. Keying cells on (model, prompt) merged them into one n=6 cell and
    # reported pass@5 = 1.0, a number neither version produced: v1 never passes,
    # and v2 has too few runs to support k=5 at all.
    rows = [
        {"case_id": "lc_001", "model": "m", "prompt": "baseline", "version": version,
         "run_number": i + 1, "passed": passed, "status": "pass" if passed else "fail",
         "checks": {}}
        for version, runs in (("v1", [False] * 3), ("v2", [True] * 3))
        for i, passed in enumerate(runs)
    ]
    assert pass_at_k_support(rows, 5) == (0, 2)
    assert isnan(calculate_pass_at_k(rows, 5))
    assert calculate_pass_at_k(rows, 3) == approx(0.5)


def test_cell_key_falls_back_to_model_and_prompt_without_a_version() -> None:
    # Rows written before `version` existed carry the "" default.
    unversioned = {"case_id": "lc_001", "model": "m", "prompt": "baseline", "version": ""}
    assert _cell_key(unversioned) == ("lc_001", ("m", "baseline"))
    assert _cell_key({**unversioned, "version": "v1"}) == ("lc_001", "v1")


def test_pooled_pass_rate_and_pass_at_1_diverge_on_unequal_cells() -> None:
    # The pooled pass rate weights runs; pass@1 averages per-cell rates. Equal n
    # makes them identical, so a disagreement is a signal that a cell lost runs -
    # which is what metrics.dataset._check_rate_consistency gates on.
    rows = make_rows({"lc_001": [False] * 5, "lc_002": [True]})
    assert calculate_pass_rate(rows) == 1 / 6
    assert calculate_pass_at_k(rows, 1) == 0.5
