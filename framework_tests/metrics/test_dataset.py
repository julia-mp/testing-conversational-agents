import json

import pytest

from metrics import dataset
from metrics.config import MetricsConfig
from metrics.dataset import IntegrityError, cells, load_run_records
from models import Case


def make_case(case_id: str) -> Case:
    return Case(
        id=case_id,
        category="business_rules",
        difficulty="medium",
        description="a case",
        input="do the thing",
    )


def raw_row(version: str, case_id: str, run: int, response: str = "ok") -> dict:
    return {
        "experiment": "exp", "agent": "ledgercore", "version": version,
        "model": "m", "prompt": "baseline", "case_id": case_id,
        "run_number": run, "input": "do the thing", "response": response,
        "input_tokens": 100, "output_tokens": 50, "error": None,
        "timestamp": "2026-07-26T12:00:00", "tool_calls": [],
    }


def processed_row(
    version: str, case_id: str, run: int, passed: bool = True, response: str = "ok"
) -> dict:
    return {
        "experiment": "exp", "case_id": case_id, "version": version,
        "model": "m", "prompt": "baseline", "run_number": run,
        "response": response, "status": "pass" if passed else "fail",
        "passed": passed, "checks": {"must_contain:x": passed},
        "warnings": [], "evaluator_checks": {}, "judge_details": {},
    }


def write(tmp_path, name, rows):
    path = tmp_path / name
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return path


def build(tmp_path, monkeypatch, raw_rows, processed_rows, runs_per_cell=2,
          case_ids=("c1", "c2")):
    monkeypatch.setattr(
        dataset, "load_test_cases", lambda agent: [make_case(c) for c in case_ids]
    )
    return MetricsConfig(
        name="exp",
        agent="ledgercore",
        raw=write(tmp_path, "raw.jsonl", raw_rows),
        processed=write(tmp_path, "processed.jsonl", processed_rows),
        runs_per_cell=runs_per_cell,
    )


def complete_grid(response: str = "ok"):
    raw, proc = [], []
    for version in ("v1", "v2"):
        for case_id in ("c1", "c2"):
            for run in (1, 2):
                raw.append(raw_row(version, case_id, run, response))
                proc.append(processed_row(version, case_id, run, response=response))
    return raw, proc


def test_joins_both_sides_and_attaches_case_metadata(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    config = build(tmp_path, monkeypatch, raw, proc)
    records = load_run_records(config)

    assert len(records) == 8
    record = records[0]
    # from raw
    assert record["output_tokens"] == 50
    assert record["tool_calls"] == []
    # from processed
    assert record["status"] == "pass"
    assert record["checks"] == {"must_contain:x": True}
    # from the case suite - present in neither file on disk
    assert record["category"] == "business_rules"
    assert record["difficulty"] == "medium"


def test_flags_generations_without_evaluations(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    config = build(tmp_path, monkeypatch, raw, proc[:-1])
    with pytest.raises(IntegrityError, match="generations with no evaluation"):
        load_run_records(config)


def test_flags_evaluations_without_generations(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    proc.append(processed_row("v3", "c1", 1))
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError, match="evaluations with no generation"):
        load_run_records(config)


def test_flags_evaluation_scored_against_superseded_generation(
    tmp_path, monkeypatch
) -> None:
    # Same keys on both sides, different text: the failure mode a key-level
    # join cannot see (a re-generated cell keeps its key).
    raw, proc = complete_grid()
    raw[0]["response"] = "regenerated after raising max_tokens"
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError, match="scored against a different generation"):
        load_run_records(config)


def test_flags_short_cells(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    raw = [r for r in raw if not (r["version"] == "v1" and r["run_number"] == 2)]
    proc = [r for r in proc if not (r["version"] == "v1" and r["run_number"] == 2)]
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError, match="cells without exactly 2 runs"):
        load_run_records(config)


def test_flags_cell_with_no_runs_at_all(tmp_path, monkeypatch) -> None:
    # v2 never ran c2: the cell is absent, not short, so it contributes no key
    # for the count-based gate to compare against runs_per_cell. Both files
    # agree, c2 is still known from v1, and every surviving cell has 2 runs -
    # so this is the one gate that can see it.
    raw, proc = complete_grid()
    dropped = lambda r: r["version"] == "v2" and r["case_id"] == "c2"
    config = build(
        tmp_path, monkeypatch,
        [r for r in raw if not dropped(r)],
        [r for r in proc if not dropped(r)],
    )
    with pytest.raises(IntegrityError, match=r"cells with no runs at all: 1 -> v2/c2"):
        load_run_records(config)


def test_suite_subset_covered_uniformly_is_a_note_not_a_violation(
    tmp_path, monkeypatch, capsys
) -> None:
    # The frozen set covers c1 only, for every version - which is what a pilot
    # over part of the suite looks like (f1_prisma runs 11 of prisma's 17
    # cases). The grid is still a rectangle, so every version is compared over
    # the same population and nothing is missing from the comparison; only the
    # denominator differs from the suite on disk, which is worth printing.
    raw, proc = complete_grid()
    config = build(
        tmp_path, monkeypatch,
        [r for r in raw if r["case_id"] == "c1"],
        [r for r in proc if r["case_id"] == "c1"],
    )
    records = load_run_records(config)
    assert len(records) == 4
    out = capsys.readouterr().out
    assert "suite cases not covered by this set: 1 -> c2" in out
    assert "[metrics][warn]" not in out


def test_absent_cell_is_a_completeness_gate(tmp_path, monkeypatch, capsys) -> None:
    raw, proc = complete_grid()
    dropped = lambda r: r["version"] == "v2" and r["case_id"] == "c2"
    config = build(
        tmp_path, monkeypatch,
        [r for r in raw if not dropped(r)],
        [r for r in proc if not dropped(r)],
    )
    records = load_run_records(config, allow_incomplete=True)
    assert len(records) == 6
    assert "cells with no runs at all" in capsys.readouterr().out


def test_allow_incomplete_does_not_waive_stale_evaluations(tmp_path, monkeypatch) -> None:
    # A stale evaluation is not a smaller dataset, it is a wrong one: the checks
    # describe text the record no longer carries. Exploratory runs get no pass.
    raw, proc = complete_grid()
    raw[0]["response"] = "regenerated after raising max_tokens"
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError, match="scored against a different generation"):
        load_run_records(config, allow_incomplete=True)


def test_allow_incomplete_does_not_waive_unknown_case_ids(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    config = build(tmp_path, monkeypatch, raw, proc, case_ids=("c1",))
    with pytest.raises(IntegrityError, match="absent from the agent's suite"):
        load_run_records(config, allow_incomplete=True)


def test_fatal_consistency_gate_still_reports_completeness_problems(
    tmp_path, monkeypatch
) -> None:
    raw, proc = complete_grid()
    raw[0]["response"] = "different"
    raw = [r for r in raw if not (r["version"] == "v2" and r["run_number"] == 2)]
    proc = [r for r in proc if not (r["version"] == "v2" and r["run_number"] == 2)]
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError) as exc:
        load_run_records(config, allow_incomplete=True)
    message = str(exc.value)
    assert "scored against a different generation" in message
    assert "cells without exactly 2 runs" in message
    assert "allow_incomplete waives only the completeness gates" in message


def test_flags_unknown_case_ids(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    config = build(tmp_path, monkeypatch, raw, proc, case_ids=("c1",))
    with pytest.raises(IntegrityError, match="absent from the agent's suite"):
        load_run_records(config)


def test_flags_duplicate_keys(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    raw.append(raw_row("v1", "c1", 1))
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError, match="duplicate"):
        load_run_records(config)


def test_reports_every_violation_not_just_the_first(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    raw[0]["response"] = "different"
    raw = [r for r in raw if not (r["version"] == "v2" and r["run_number"] == 2)]
    proc = [r for r in proc if not (r["version"] == "v2" and r["run_number"] == 2)]
    config = build(tmp_path, monkeypatch, raw, proc)
    with pytest.raises(IntegrityError) as exc:
        load_run_records(config)
    message = str(exc.value)
    assert "scored against a different generation" in message
    assert "cells without exactly 2 runs" in message


def test_allow_incomplete_warns_and_returns_records(tmp_path, monkeypatch, capsys) -> None:
    raw, proc = complete_grid()
    config = build(tmp_path, monkeypatch, raw, proc[:-1])
    records = load_run_records(config, allow_incomplete=True)
    assert len(records) == 7
    assert "[metrics][warn]" in capsys.readouterr().out


def test_cells_groups_by_version_and_case(tmp_path, monkeypatch) -> None:
    raw, proc = complete_grid()
    config = build(tmp_path, monkeypatch, raw, proc)
    grouped = cells(load_run_records(config))
    assert set(grouped) == {("v1", "c1"), ("v1", "c2"), ("v2", "c1"), ("v2", "c2")}
    assert all(len(runs) == 2 for runs in grouped.values())


def unscored_processed_row(
    version: str, case_id: str, run: int, status: str = "no_response"
) -> dict:
    """A run that was recorded but never scored."""
    row = processed_row(version, case_id, run)
    row.update(
        status=status, passed=None, checks={},
        error="Timeout: request timed out",
    )
    return row


def test_a_full_but_under_measured_cell_is_reported(tmp_path, monkeypatch) -> None:
    raw = [raw_row("v1", c, r) for c in ("c1", "c2") for r in (1, 2)]
    processed = [processed_row("v1", "c1", 1), unscored_processed_row("v1", "c1", 2)]
    processed += [processed_row("v1", "c2", r) for r in (1, 2)]
    config = build(tmp_path, monkeypatch, raw, processed)

    with pytest.raises(IntegrityError) as excinfo:
        load_run_records(config)

    message = str(excinfo.value)
    assert "fewer than 2 scored runs" in message
    assert "v1/c1=1" in message
    assert "v1/c2" not in message
    # the grid itself is complete, so the run-count gate stays quiet
    assert "cells without exactly 2 runs" not in message


def test_the_unscored_fields_survive_the_join(tmp_path, monkeypatch) -> None:
    raw = [raw_row("v1", c, r) for c in ("c1", "c2") for r in (1, 2)]
    processed = [processed_row("v1", c, r) for c in ("c1", "c2") for r in (1, 2)]
    processed[0] = unscored_processed_row("v1", "c1", 1)
    config = build(tmp_path, monkeypatch, raw, processed)

    records = load_run_records(config, allow_incomplete=True)

    unscored = [r for r in records if r["status"] == "no_response"][0]
    assert unscored["error"] == "Timeout: request timed out"
