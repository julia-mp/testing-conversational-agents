from math import isnan

from pytest import approx

from metrics.estimators import (
    _cell_key,
    calculate_error_rate,
    calculate_no_response_rate,
    calculate_pass_at_k,
    calculate_pass_rate,
    calculate_warn_rate,
    is_scored,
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


# unscored runs are not outcomes


def unscored_row(status="error", case_id="lc_001", run_number=99) -> dict:
    """A run with no verdict, so `passed` is None. `status` picks which half of
    the run failed to happen: "no_response" or "error"."""
    return {
        "case_id": case_id,
        "model": "m",
        "prompt": "baseline",
        "version": "v",
        "run_number": run_number,
        "passed": None,
        "status": status,
        "checks": {},
    }


def errored_row(case_id="lc_001", run_number=99) -> dict:
    return unscored_row("error", case_id, run_number)


def test_an_errored_run_leaves_the_pass_rate_untouched() -> None:
    rows = make_rows({"lc_001": [True, False]})
    assert calculate_pass_rate(rows) == approx(0.5)
    assert calculate_pass_rate(rows + [errored_row()]) == approx(0.5)


def test_both_unscored_statuses_leave_the_pass_rate_untouched() -> None:
    rows = make_rows({"lc_001": [True, False]})
    both = rows + [unscored_row("error", run_number=98),
                   unscored_row("no_response", run_number=99)]
    assert calculate_pass_rate(both) == approx(0.5)


def test_the_unscored_rates_are_reported_over_every_attempted_run() -> None:
    rows = make_rows({"lc_001": [True, False]}) + [errored_row()]
    assert calculate_error_rate(rows) == approx(1 / 3)
    assert calculate_error_rate(make_rows({"lc_001": [True]})) == 0.0


def test_the_two_unscored_rates_are_kept_apart() -> None:
    rows = make_rows({"lc_001": [True, False]})
    rows += [unscored_row("no_response", run_number=3),
             unscored_row("no_response", run_number=4),
             unscored_row("error", run_number=5)]

    assert calculate_no_response_rate(rows) == approx(0.4)
    assert calculate_error_rate(rows) == approx(0.2)
    assert calculate_pass_rate(rows) == approx(0.5)


def test_the_warn_rate_shares_the_pass_rate_denominator() -> None:
    rows = make_rows({"lc_001": [True, True]})
    rows[0]["status"] = "warn"
    assert calculate_warn_rate(rows) == approx(0.5)
    assert calculate_warn_rate(rows + [errored_row()]) == approx(0.5)


def test_errors_shrink_a_cell_rather_than_failing_it() -> None:
    rows = make_rows({"lc_001": [True] * 5})
    for row in rows[3:]:
        row.update(passed=None, status="error")

    assert calculate_pass_at_k(rows, 3) == approx(1.0)
    assert isnan(calculate_pass_at_k(rows, 5))
    assert pass_at_k_support(rows, 5) == (0, 1)


def test_a_wholly_errored_cell_contributes_no_estimate() -> None:
    rows = make_rows({"lc_001": [True] * 3, "lc_002": [True] * 3})
    for row in rows[3:]:
        row.update(passed=None, status="error")

    # lc_002 vanishes from the cell set entirely rather than scoring 0.
    assert pass_at_k_support(rows, 1) == (1, 1)
    assert calculate_pass_at_k(rows, 1) == approx(1.0)


def test_rows_written_before_these_statuses_still_count_as_scored() -> None:
    row = {"case_id": "lc_001", "model": "m", "prompt": "p", "version": "v",
           "run_number": 1, "passed": True, "checks": {}}
    assert is_scored(row) is True
    assert calculate_pass_rate([row]) == approx(1.0)
