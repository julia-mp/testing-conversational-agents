from math import isnan

from pytest import approx

from metrics.aggregate import (
    _multiset_jaccard,
    _normalized_lcs,
    cell_metrics,
    cell_table,
    check_agreement,
    config_table,
    field_presence_agreement,
    summary,
)
from models import MeasuresSpec

SPEC = MeasuresSpec(
    fields=["summary", "root_cause", "confidence"],
    conditional=["mitigation"],
    enums={"confidence": ["high", "medium", "low", "inconclusive"]},
)


def run(
    version="v1",
    case_id="c1",
    run_number=1,
    passed=True,
    checks=None,
    response_words=100,
    tool_sequence=(),
    fields_present=("summary", "root_cause", "confidence"),
    conditional_fields_present=(),
    enum_confidence="high",
    **extra,
) -> dict:
    return {
        "version": version, "model": "m", "prompt": "baseline",
        "case_id": case_id, "run_number": run_number,
        "category": "single_cause", "difficulty": "medium",
        "passed": passed, "status": "pass" if passed else "fail",
        "checks": {"a": passed} if checks is None else checks,
        "warnings": [], "warning_names": [],
        "failed_check_names": [] if passed else ["a"],
        "response_words": response_words,
        "tool_sequence": list(tool_sequence),
        "n_tool_calls": len(tool_sequence),
        "fields_present": list(fields_present),
        "conditional_fields_present": list(conditional_fields_present),
        "enum_confidence": enum_confidence,
        **extra,
    }


# --- cross-run stability ---------------------------------------------------


def test_check_agreement_is_one_when_every_run_agrees() -> None:
    runs = [run(run_number=i, checks={"a": True, "b": False}) for i in range(1, 6)]
    assert check_agreement(runs) == approx(1.0)


def test_check_agreement_drops_when_runs_disagree() -> None:
    runs = [run(run_number=i, checks={"a": i <= 3}) for i in range(1, 6)]
    assert check_agreement(runs) == approx(0.6)


def test_absent_check_counts_as_disagreement() -> None:
    # A run that fails to compile emits fewer checks. Comparing only the
    # checks both runs happen to share would score this as full agreement.
    runs = [
        run(run_number=1, checks={"code_compiles": True, "test_x": True}),
        run(run_number=2, checks={"code_compiles": False}),
    ]
    # code_compiles: modal freq 1/2; test_x: present/absent, modal freq 1/2.
    assert check_agreement(runs) == approx(0.5)


def test_check_agreement_is_nan_without_checks() -> None:
    assert isnan(check_agreement([run(checks={}), run(checks={})]))


def test_field_presence_agreement_normalised_to_zero_at_even_split() -> None:
    consistent = [run(run_number=i) for i in range(1, 5)]
    assert field_presence_agreement(consistent, SPEC) == approx(1.0)

    split = [
        run(run_number=1, fields_present=("summary", "root_cause", "confidence")),
        run(run_number=2, fields_present=("summary", "root_cause", "confidence")),
        run(run_number=3, fields_present=("summary", "root_cause")),
        run(run_number=4, fields_present=("summary", "root_cause")),
    ]
    # summary/root_cause/mitigation are unanimous (1.0); confidence splits 2-2 (0.0).
    assert field_presence_agreement(split, SPEC) == approx(0.75)


def test_multiset_jaccard_respects_call_counts() -> None:
    assert _multiset_jaccard(["a", "b"], ["a", "b"]) == approx(1.0)
    assert _multiset_jaccard(["a", "b"], ["b", "a"]) == approx(1.0)  # order-blind
    assert _multiset_jaccard(["a", "a", "a"], ["a"]) == approx(1 / 3)
    assert _multiset_jaccard(["a"], ["b"]) == approx(0.0)


def test_normalized_lcs_is_order_aware() -> None:
    assert _normalized_lcs(["a", "b"], ["a", "b"]) == approx(1.0)
    assert _normalized_lcs(["a", "b"], ["b", "a"]) == approx(0.5)  # order matters
    assert _normalized_lcs(["a"], ["b"]) == approx(0.0)


def test_trace_stability_is_nan_when_no_tools_were_called() -> None:
    # Not perfect stability - no measurement.
    runs = [run(run_number=i, tool_sequence=()) for i in range(1, 6)]
    metrics = cell_metrics(runs, None)
    assert isnan(metrics["tool_trace_stability_jaccard"])
    assert isnan(metrics["tool_trace_stability_lcs"])


def test_trace_stability_scores_identical_traces() -> None:
    runs = [run(run_number=i, tool_sequence=("q", "s")) for i in range(1, 6)]
    metrics = cell_metrics(runs, None)
    assert metrics["tool_trace_stability_jaccard"] == approx(1.0)
    assert metrics["tool_trace_stability_lcs"] == approx(1.0)


# --- cell level ------------------------------------------------------------


def test_cell_metrics_counts_and_pass_at_k() -> None:
    runs = [run(run_number=i, passed=i <= 2) for i in range(1, 6)]
    metrics = cell_metrics(runs, SPEC)
    assert (metrics["n"], metrics["c"]) == (5, 2)
    assert metrics["pass_rate"] == approx(0.4)
    assert metrics["pass_at_1"] == approx(0.4)
    assert metrics["pass_at_3"] == approx(0.9)
    assert metrics["outcome_consistency"] == "mixed"


def test_cell_outcome_consistency_labels() -> None:
    assert cell_metrics([run(run_number=i) for i in range(1, 4)], None)[
        "outcome_consistency"
    ] == "all_pass"
    assert cell_metrics(
        [run(run_number=i, passed=False) for i in range(1, 4)], None
    )["outcome_consistency"] == "all_fail"


def test_numeric_measures_get_dispersion_stats() -> None:
    runs = [run(run_number=i, response_words=w) for i, w in enumerate([100, 200], 1)]
    metrics = cell_metrics(runs, None)
    assert metrics["response_words_mean"] == approx(150)
    assert metrics["response_words_sd"] == approx(70.7106, abs=1e-3)
    assert metrics["response_words_min"] == 100
    assert metrics["response_words_max"] == 200
    assert metrics["response_words_cv"] == approx(metrics["response_words_sd"] / 150)


def test_sd_is_nan_for_a_single_run() -> None:
    assert isnan(cell_metrics([run()], None)["response_words_sd"])


def test_enum_mode_and_spread(tmp_path) -> None:
    runs = [
        run(run_number=1, enum_confidence="high"),
        run(run_number=2, enum_confidence="high"),
        run(run_number=3, enum_confidence="medium"),
    ]
    metrics = cell_metrics(runs, SPEC)
    assert metrics["enum_confidence_mode"] == "high"
    assert metrics["enum_confidence_distinct"] == 2


def test_no_spec_omits_field_and_enum_cell_metrics() -> None:
    metrics = cell_metrics([run()], None)
    assert "field_presence_agreement" not in metrics
    assert "enum_confidence_mode" not in metrics


# --- config level ----------------------------------------------------------


def build_records() -> list[dict]:
    records = []
    for case_id, outcomes in {"c1": [True] * 5, "c2": [True, False, False, False, False]}.items():
        for i, passed in enumerate(outcomes, 1):
            records.append(run(case_id=case_id, run_number=i, passed=passed,
                               response_words=100 + i))
    return records


def test_config_metrics_aggregate_over_cells() -> None:
    records = build_records()
    cells = cell_table(records, SPEC)
    configs = config_table(records, cells, SPEC)
    assert len(configs) == 1

    config = configs[0]
    assert config["n_runs"] == 10
    assert config["n_cells"] == 2
    assert config["approval_rate"] == approx(0.6)
    assert config["pass_at_1"] == approx(0.6)
    assert config["cells_all_pass"] == 1
    assert config["cells_mixed"] == 1
    assert config["cells_all_fail"] == 0
    # pass@5: c1 is certain, c2 has one success in five -> both reach 1.0
    assert config["flakiness_gap"] == approx(config["pass_at_5"] - config["pass_at_1"])


def test_config_separates_within_and_between_cell_variance() -> None:
    # Identical spread inside each cell, different cell means: within-cell sd
    # must stay flat while between-cell sd carries the difference.
    records = []
    for case_id, base in (("c1", 100), ("c2", 500)):
        for i, offset in enumerate([0, 10], 1):
            records.append(run(case_id=case_id, run_number=i,
                               response_words=base + offset))
    cells = cell_table(records, None)
    config = config_table(records, cells, None)[0]
    assert config["response_words_within_cell_sd"] == approx(7.0710, abs=1e-3)
    assert config["response_words_between_cell_sd"] == approx(400 / 2**0.5, abs=1e-3)


def test_config_reports_stability_denominator() -> None:
    # One cell uses tools, one does not: the mean must be over the measurable
    # cell only, and say so.
    records = [run(case_id="c1", run_number=i, tool_sequence=("q",)) for i in (1, 2)]
    records += [run(case_id="c2", run_number=i) for i in (1, 2)]
    cells = cell_table(records, None)
    config = config_table(records, cells, None)[0]
    assert config["tool_trace_stability_jaccard"] == approx(1.0)
    assert config["tool_trace_stability_jaccard_cells"] == 1


def test_summary_inventories_count_occurrences_and_cells() -> None:
    records = [
        run(case_id="c1", run_number=1, passed=False),
        run(case_id="c1", run_number=2, passed=False),
        run(case_id="c2", run_number=1, passed=False),
    ]
    cells = cell_table(records, SPEC)
    out = summary(records, cells, SPEC)["v1"]
    # Same check failing three times, across two distinct cells.
    assert out["failed_checks"]["a"] == {"count": 3, "cells": 2}
    assert out["by_category"]["single_cause"]["n_runs"] == 3
    assert out["enum_distributions"]["confidence"]["high"] == 3
