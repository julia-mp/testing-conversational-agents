from math import isnan

from pytest import approx

from core.report import _common_prefix, _matrix_cell, print_case_version_matrix
from metrics.functional_metrics import (
    _cell_key,
    _pass_at_k_estimate,
    build_summary,
    calculate_approval_rate,
    calculate_pass_at_k,
    case_version_matrix,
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
    assert _pass_at_k_estimate(5, 0, 3) == approx(0.0)
    assert _pass_at_k_estimate(5, 1, 3) == approx(0.6)
    assert _pass_at_k_estimate(5, 2, 3) == approx(0.9)
    assert _pass_at_k_estimate(5, 3, 3) == approx(1.0)
    assert _pass_at_k_estimate(5, 5, 5) == approx(1.0)


def test_pass_at_1_equals_empirical_rate() -> None:
    for c in range(6):
        assert _pass_at_k_estimate(5, c, 1) == approx(c / 5)


def test_estimator_is_nan_when_k_exceeds_n() -> None:
    # Undefined, not 1.0: an all-fail n=3 cell must never report pass@5 = 100%.
    assert isnan(_pass_at_k_estimate(3, 0, 5))
    assert isnan(_pass_at_k_estimate(3, 3, 5))
    assert isnan(_pass_at_k_estimate(1, 0, 3))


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


def test_summary_reports_pass_at_k_coverage() -> None:
    rows = make_rows({"lc_001": [True] * 5, "lc_002": [True] * 3})
    overall = build_summary(rows)["overall"]
    assert overall["cells"] == 2
    assert overall["pass_at_k_cells"] == {1: 2, 3: 2, 5: 1}
    assert overall["pass_at_5"] == 1.0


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
    assert build_summary(rows)["overall"]["cells"] == 2


def test_cell_key_falls_back_to_model_and_prompt_without_a_version() -> None:
    # Rows written before `version` existed carry the "" default.
    unversioned = {"case_id": "lc_001", "model": "m", "prompt": "baseline", "version": ""}
    assert _cell_key(unversioned) == ("lc_001", ("m", "baseline"))
    assert _cell_key({**unversioned, "version": "v1"}) == ("lc_001", "v1")


def test_approval_rate_and_pass_at_1_diverge_on_unequal_cells() -> None:
    # approval_rate pools rows; pass@1 averages per-cell rates. Equal n makes
    # them identical, so a disagreement is a signal that a cell lost runs.
    rows = make_rows({"lc_001": [False] * 5, "lc_002": [True]})
    assert calculate_approval_rate(rows) == 1 / 6
    assert calculate_pass_at_k(rows, 1) == 0.5


def _row(version: str, case_id: str, run: int, status: str) -> dict:
    return {
        "version": version,
        "case_id": case_id,
        "run_number": run,
        "model": "m",
        "prompt": "baseline",
        "passed": status != "fail",
        "status": status,
        "checks": {},
    }


def test_matrix_splits_counts_per_version_and_case() -> None:
    rows = [
        _row("v1", "c1", 1, "pass"),
        _row("v1", "c1", 2, "warn"),
        _row("v1", "c1", 3, "fail"),
        _row("v2", "c1", 1, "fail"),
    ]

    matrix = case_version_matrix(rows)

    # warn counts as passed, so v1/c1 is 2 passed of 3 with 1 of them drifted.
    assert matrix["v1"]["c1"] == {"total": 3, "passed": 2, "warned": 1, "failed": 1}
    assert matrix["v2"]["c1"] == {"total": 1, "passed": 0, "warned": 0, "failed": 1}


def test_matrix_keeps_both_axes_separate() -> None:
    # One case failing entirely on one version, and passing on the other, is the
    # shape the collapsed BY TEST CASE view cannot distinguish from flakiness.
    rows = [_row("v1", "c1", i, "fail") for i in range(1, 4)]
    rows += [_row("v2", "c1", i, "pass") for i in range(1, 4)]

    matrix = case_version_matrix(rows)

    assert matrix["v1"]["c1"]["passed"] == 0
    assert matrix["v2"]["c1"]["passed"] == 3


def test_summary_exposes_the_matrix() -> None:
    summary = build_summary([_row("v1", "c1", 1, "pass")])
    assert summary["by_case_version"]["v1"]["c1"]["passed"] == 1


def test_matrix_cell_marks_warnings_and_absent_cells() -> None:
    assert _matrix_cell({"total": 5, "passed": 5, "warned": 0, "failed": 0}) == "5/5"
    assert _matrix_cell({"total": 5, "passed": 4, "warned": 2, "failed": 1}) == "4/5+2"
    assert _matrix_cell({"total": 0, "passed": 0, "warned": 0, "failed": 0}) == "-"
    assert _matrix_cell(None) == "-"


def test_version_prefix_is_stripped_only_at_word_boundaries() -> None:
    assert _common_prefix(["lc_baseline_gpt54", "lc_baseline_haiku45"]) == "lc_baseline_"
    # gpt54/gpt4o share "gpt" but not a full word, so nothing is stripped.
    assert _common_prefix(["gpt54", "gpt4o"]) == ""
    assert _common_prefix(["only_one"]) == ""


def test_matrix_renders_every_case_when_columns_wrap(capsys) -> None:
    rows = [_row("v1", f"c{i}", 1, "pass") for i in range(12)]

    print_case_version_matrix(case_version_matrix(rows), max_width=40)
    out = capsys.readouterr().out

    # Chunking must not drop columns: every case appears in some chunk.
    for i in range(12):
        assert f"c{i}" in out
    # Only the table body is width-constrained; the title and legend are fixed.
    body = [line for line in out.splitlines() if "c1" in line or line.startswith("v1")]
    assert body
    assert max(len(line.rstrip()) for line in body) <= 40
