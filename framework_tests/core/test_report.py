from core.report import _common_prefix, _matrix_cell, print_case_version_matrix
from metrics.console import case_version_matrix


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
