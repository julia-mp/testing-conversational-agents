from metrics.console import build_summary, case_version_matrix


def make_rows(cells: dict[str, list[bool]]) -> list[dict]:
    """Build evaluation rows from {case_id: [passed per run]}, one configuration
    throughout, so each case is exactly one cell."""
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


def _row(version: str, case_id: str, run: int, status: str) -> dict:
    return {
        "version": version,
        "case_id": case_id,
        "run_number": run,
        "model": "m",
        "prompt": "baseline",
        "passed": None if status in ("error", "no_response") else status != "fail",
        "status": status,
        "checks": {},
    }


def test_summary_reports_pass_at_k_coverage() -> None:
    rows = make_rows({"lc_001": [True] * 5, "lc_002": [True] * 3})
    overall = build_summary(rows)["overall"]
    assert overall["cells"] == 2
    assert overall["pass_at_k_cells"] == {1: 2, 2: 2, 3: 2, 5: 1}
    assert overall["pass_at_5"] == 1.0


def test_summary_counts_cells_per_configuration() -> None:
    # Two versions of one case are two cells, not one pooled cell.
    rows = [
        _row(version, "lc_001", i, status)
        for version, status in (("v1", "fail"), ("v2", "pass"))
        for i in range(1, 4)
    ]
    assert build_summary(rows)["overall"]["cells"] == 2


def test_summary_reports_pass_rate_not_approval_rate() -> None:
    # One name for passes/runs across every level: console, cells, configs.
    rows = make_rows({"lc_001": [True, False]})
    summary = build_summary(rows)
    assert summary["overall"]["pass_rate"] == 0.5
    assert summary["by_version"]["v"]["pass_rate"] == 0.5
    assert summary["by_case"]["lc_001"]["pass_rate"] == 0.5


def test_matrix_splits_counts_per_version_and_case() -> None:
    rows = [
        _row("v1", "c1", 1, "pass"),
        _row("v1", "c1", 2, "warn"),
        _row("v1", "c1", 3, "fail"),
        _row("v2", "c1", 1, "fail"),
    ]

    matrix = case_version_matrix(rows)

    # warn counts as passed, so v1/c1 is 2 passed of 3 with 1 of them drifted.
    assert matrix["v1"]["c1"] == {
        "total": 3, "scored": 3, "passed": 2, "warned": 1, "failed": 1,
        "no_response": 0, "errored": 0,
    }
    assert matrix["v2"]["c1"] == {
        "total": 1, "scored": 1, "passed": 0, "warned": 0, "failed": 1,
        "no_response": 0, "errored": 0,
    }


def test_an_unscored_run_is_neither_passed_nor_failed_in_a_cell() -> None:
    """The two unscored kinds stay in separate columns."""
    rows = [
        _row("v1", "c1", 1, "pass"),
        _row("v1", "c1", 2, "fail"),
        _row("v1", "c1", 3, "error"),
        _row("v1", "c1", 4, "no_response"),
    ]

    cell = case_version_matrix(rows)["v1"]["c1"]

    assert cell == {
        "total": 4, "scored": 2, "passed": 1, "warned": 0, "failed": 1,
        "no_response": 1, "errored": 1,
    }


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
