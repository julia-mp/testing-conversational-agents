from core.report import _common_prefix, _matrix_cell, print_case_version_matrix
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
        "passed": status != "fail",
        "status": status,
        "checks": {},
    }


def test_summary_reports_pass_at_k_coverage() -> None:
    rows = make_rows({"lc_001": [True] * 5, "lc_002": [True] * 3})
    overall = build_summary(rows)["overall"]
    assert overall["cells"] == 2
    assert overall["pass_at_k_cells"] == {1: 2, 3: 2, 5: 1}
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
