from math import isnan

from pytest import approx

from metrics.aggregate import (
    _multiset_jaccard,
    _normalized_lcs,
    breakdowns,
    case_table,
    cell_metrics,
    cell_table,
    check_agreement,
    check_inventory,
    config_table,
    evaluator_stats,
    field_presence_agreement,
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
        "response": "r",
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
    configs = config_table(records, cells)
    assert len(configs) == 1

    config = configs[0]
    assert config["n_runs"] == 10
    assert config["n_cells"] == 2
    assert config["pass_rate"] == approx(0.6)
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
    config = config_table(records, cells)[0]
    assert config["response_words_within_cell_sd"] == approx(7.0710, abs=1e-3)
    assert config["response_words_between_cell_sd"] == approx(400 / 2**0.5, abs=1e-3)


def test_config_reports_stability_denominator() -> None:
    # One cell uses tools, one does not: the mean must be over the measurable
    # cell only, and say so.
    records = [run(case_id="c1", run_number=i, tool_sequence=("q",)) for i in (1, 2)]
    records += [run(case_id="c2", run_number=i) for i in (1, 2)]
    cells = cell_table(records, None)
    config = config_table(records, cells)[0]
    assert config["tool_trace_stability_jaccard"] == approx(1.0)
    assert config["tool_trace_stability_jaccard_cells"] == 1


def test_breakdowns_inventory_counts_occurrences_and_cells() -> None:
    records = [
        run(case_id="c1", run_number=1, passed=False),
        run(case_id="c1", run_number=2, passed=False),
        run(case_id="c2", run_number=1, passed=False),
    ]
    out = breakdowns(records, SPEC)["v1"]
    # Same check failing three times, across two distinct cells.
    assert out["failed_checks"]["a"] == {"count": 3, "cells": 2}
    assert out["by_category"]["single_cause"]["n_runs"] == 3
    assert out["enum_distributions"]["confidence"]["high"] == 3


def test_config_numeric_mean_is_unweighted_by_cell_size() -> None:
    # A partial grid: c1 kept 4 runs at 100 words, c2 kept 1 run at 200. Pooling
    # runs gives 120; one vote per case gives 150. The second is the honest read
    # of "how long does this configuration write", since c2 is not 4x less real.
    records = [run(case_id="c1", run_number=i, response_words=100) for i in range(1, 5)]
    records += [run(case_id="c2", run_number=1, response_words=200)]
    config = config_table(records, cell_table(records, None))[0]
    assert config["response_words_mean"] == approx(150)


# --- case level ------------------------------------------------------------


def test_case_table_pools_a_case_across_versions() -> None:
    records = [
        run(version=v, case_id="c1", run_number=i, passed=(v == "v2"))
        for v in ("v1", "v2")
        for i in (1, 2)
    ]
    cases = case_table(records, cell_table(records, None))
    assert len(cases) == 1
    case = cases[0]
    assert case["n_runs"] == 4
    assert case["n_versions"] == 2
    assert case["pass_rate"] == approx(0.5)
    # One version passes it, so it is a hard case, not a suspect oracle.
    assert case["cells_all_fail"] == 1
    assert case["cells_all_pass"] == 1
    assert case["fails_on_every_version"] is False


def test_case_flagged_when_no_version_ever_passes_it() -> None:
    # The bad-oracle signal: three model families, never a single pass.
    records = [
        run(version=v, case_id="c1", run_number=i, passed=False)
        for v in ("v1", "v2", "v3")
        for i in (1, 2)
    ]
    case = case_table(records, cell_table(records, None))[0]
    assert case["fails_on_every_version"] is True
    assert case["top_failed_check"] == "a"


# --- oracle review queue ---------------------------------------------------


def test_check_inventory_flags_a_check_that_never_passes() -> None:
    records = [
        run(version=v, case_id="c1", run_number=1,
            checks={"must_contain:x": False, "must_contain:y": v == "v1"},
            passed=False)
        for v in ("v1", "v2", "v3")
    ]
    inventory = check_inventory(records)

    always = inventory["by_check"]["must_contain:x"]
    assert always["runs"] == 3
    assert always["failed"] == 3
    assert always["cells_failed"] == 3
    assert always["never_passed"] is True

    sometimes = inventory["by_check"]["must_contain:y"]
    assert sometimes["failed"] == 2
    assert sometimes["fail_rate"] == approx(2 / 3)
    assert sometimes["never_passed"] is False


def test_check_inventory_rolls_up_by_oracle_family() -> None:
    # Distinct check names sharing a prefix: only the family view can show that
    # the format rules as a group are what is failing.
    records = [
        run(run_number=i, passed=False, checks={
            "format_must_match:^# ": False,
            "format_must_not_match:(?i)study shows": False,
            "required_fact:scope": True,
        })
        for i in (1, 2)
    ]
    families = check_inventory(records)["by_family"]
    assert families["format_must_match"]["failed"] == 2
    assert families["format_must_not_match"]["failed"] == 2
    # A family that never failed is absent: this is a review queue, not a census.
    assert "required_fact" not in families


def test_evaluator_stats_pass_only_when_all_own_checks_pass() -> None:
    records = [
        run(run_number=1, evaluator_checks={
            "FormatEvaluator": {"a": True, "b": True},
            "LengthEvaluator": {"c": False},
        }),
        run(run_number=2, evaluator_checks={
            "FormatEvaluator": {"a": True, "b": False},
            "LengthEvaluator": {"c": True},
        }),
    ]
    stats = evaluator_stats(records)
    assert stats["FormatEvaluator"] == {"total": 2, "passed": 1, "pass_rate": approx(0.5)}
    assert stats["LengthEvaluator"]["passed"] == 1


def test_breakdowns_splits_evaluator_stats_per_version() -> None:
    # The distinction that separates a broken oracle from a model-specific
    # failure: same evaluator, failing under one version only.
    records = [
        run(version="v1", run_number=1,
            evaluator_checks={"FormatEvaluator": {"a": True}}),
        run(version="v2", run_number=1,
            evaluator_checks={"FormatEvaluator": {"a": False}}),
    ]
    out = breakdowns(records, None)
    assert out["v1"]["by_evaluator"]["FormatEvaluator"]["pass_rate"] == 1.0
    assert out["v2"]["by_evaluator"]["FormatEvaluator"]["pass_rate"] == 0.0


# unscored runs


def unscored_run(status="error", response_words=100, **kwargs) -> dict:
    """A run with no verdict. `status` says which half of the run failed to
    happen: "no_response" generated nothing, "error" could not be scored."""
    row = run(response_words=response_words, **kwargs)
    row.update(
        passed=None, status=status, checks={}, failed_check_names=[],
        error="provider exploded",
    )
    return row


def errored_run(**kwargs) -> dict:
    return unscored_run("error", **kwargs)


def test_a_cell_reports_both_denominators() -> None:
    runs = [run(run_number=1), run(run_number=2, passed=False),
            errored_run(run_number=3)]

    cell = cell_metrics(runs, None)

    # n is what the pass metrics divide by; n_runs is what was attempted.
    assert cell["n_runs"] == 3
    assert cell["n"] == 2
    assert cell["n_errors"] == 1
    assert cell["c"] == 1
    assert cell["pass_rate"] == approx(0.5)
    assert cell["error_rate"] == approx(1 / 3)
    assert cell["pass_at_1"] == approx(0.5)
    assert isnan(cell["pass_at_3"])


def test_a_cell_counts_the_two_unscored_kinds_separately() -> None:
    runs = [run(run_number=1),
            unscored_run("no_response", run_number=2),
            unscored_run("error", run_number=3)]

    cell = cell_metrics(runs, None)

    assert cell["n"] == 1
    assert cell["n_no_response"] == 1
    assert cell["n_errors"] == 1
    assert cell["no_response_rate"] == approx(1 / 3)
    assert cell["error_rate"] == approx(1 / 3)


def test_a_cell_that_never_got_a_verdict_is_not_an_all_fail_cell() -> None:
    cell = cell_metrics([errored_run(run_number=i) for i in (1, 2)], None)


    assert cell["outcome_consistency"] == "no_verdict"
    assert isnan(cell["pass_rate"])
    assert cell["error_rate"] == 1.0


def test_a_case_that_only_errored_is_not_flagged_as_a_broken_oracle() -> None:
    records = [errored_run(version=v, run_number=1) for v in ("v1", "v2")]

    case = case_table(records, cell_table(records, None))[0]

    assert case["cells_no_verdict"] == 2
    assert case["cells_all_fail"] == 0
    assert case["fails_on_every_version"] is False


def test_drift_measures_keep_a_run_whose_judge_failed() -> None:
    runs = [run(run_number=1, response_words=100),
            errored_run(run_number=2, response_words=300)]

    cell = cell_metrics(runs, None)

    assert cell["response_words_mean"] == approx(200)


def test_drift_measures_drop_a_run_that_generated_nothing() -> None:
    runs = [run(run_number=1, response_words=100),
            unscored_run("no_response", run_number=2, response_words=0)]

    cell = cell_metrics(runs, None)

    assert cell["response_words_mean"] == approx(100)


def test_a_token_limit_fail_counts_as_a_fail_but_not_as_behaviour() -> None:
    truncated = run(run_number=2, passed=False, response="", response_words=0,
                    checks={"within_token_limit": False})
    runs = [run(run_number=1, response_words=100), truncated]

    cell = cell_metrics(runs, None)

    assert cell["n"] == 2
    assert cell["c"] == 1
    assert cell["n_no_response"] == 0
    assert cell["n_errors"] == 0
    assert cell["response_words_mean"] == approx(100)


def test_a_config_reports_its_unscored_rates_beside_its_pass_rate() -> None:
    records = [run(case_id="c1", run_number=1), run(case_id="c1", run_number=2),
               unscored_run("no_response", case_id="c2", run_number=1),
               unscored_run("error", case_id="c2", run_number=2)]

    config = config_table(records, cell_table(records, None))[0]

    assert config["n_runs"] == 4
    assert config["n_scored"] == 2
    assert config["n_no_response"] == 1
    assert config["n_errors"] == 1
    assert config["pass_rate"] == approx(1.0)
    assert config["no_response_rate"] == approx(0.25)
    assert config["error_rate"] == approx(0.25)
    assert config["cells_no_verdict"] == 1


def test_an_evaluator_that_never_answered_is_not_credited_with_a_pass() -> None:
    records = [
        run(run_number=1, evaluator_checks={"CheckEvalJudge": {"c1": True}}),
        errored_run(run_number=2, evaluator_checks={"CheckEvalJudge": {}}),
    ]

    stats = evaluator_stats(records)

    assert stats["CheckEvalJudge"] == {"total": 1, "passed": 1, "pass_rate": 1.0}


# shaped specs

SHAPED_SPEC = MeasuresSpec(
    shapes={
        "explanation": {"fields": ["summary", "root_cause", "confidence"]},
        "service_set": {"fields": ["summary", "affected_services", "confidence"]},
    },
    by_request_type={"open_diagnosis": "explanation", "blast_radius": "service_set"},
)


def test_field_presence_agreement_uses_the_cells_own_shape() -> None:
    runs = [
        run(run_number=i, fields_present=("summary", "affected_services", "confidence"))
        for i in (1, 2)
    ]
    assert field_presence_agreement(runs, SHAPED_SPEC, "blast_radius") == 1.0

    split = [
        run(run_number=1, fields_present=("summary", "affected_services", "confidence")),
        run(run_number=2, fields_present=("summary", "confidence")),
    ]
    assert field_presence_agreement(split, SHAPED_SPEC, "blast_radius") == approx(2 / 3)


def test_field_presence_agreement_is_nan_without_a_shape() -> None:
    runs = [run(run_number=i) for i in (1, 2)]
    assert isnan(field_presence_agreement(runs, SHAPED_SPEC, "triage"))


# pass^k alongside pass@k


def test_cell_carries_both_k_metrics() -> None:
    runs = [run(run_number=i, passed=p)
            for i, p in enumerate([True, True, True, False, False], start=1)]
    cell = cell_metrics(runs, None)
    assert cell["pass_at_5"] == 1.0
    assert cell["pass_hat_5"] == 0.0
    assert cell["pass_hat_3"] == approx(1 / 10)
    assert cell["pass_hat_1"] == approx(cell["pass_at_1"])


def test_config_reliability_gap_opens_opposite_the_flakiness_gap() -> None:
    flaky = [run(case_id="c1", run_number=i, passed=p)
             for i, p in enumerate([True, True, True, False, False], start=1)]
    config = config_table(flaky, cell_table(flaky, None))[0]
    assert config["flakiness_gap"] == approx(0.4)
    assert config["reliability_gap"] == approx(0.6)

    clean = [run(case_id="c1", run_number=i) for i in range(1, 6)]
    config = config_table(clean, cell_table(clean, None))[0]
    assert config["flakiness_gap"] == 0.0
    assert config["reliability_gap"] == 0.0


def test_config_pass_hat_skips_short_cells_like_pass_at() -> None:
    records = [run(case_id="c1", run_number=i) for i in range(1, 6)]
    records += [run(case_id="c2", run_number=i) for i in (1, 2)]
    config = config_table(records, cell_table(records, None))[0]
    assert config["pass_hat_5"] == 1.0
    assert config["pass_at_5_cells"] == 1
    assert config["pass_at_5_unsupported_cells"] == 1


def test_gaps_are_taken_at_the_design_n_not_a_fixed_k() -> None:
    flaky = [run(case_id="c1", run_number=i, passed=p)
             for i, p in enumerate([True, True, False], start=1)]
    config = config_table(flaky, cell_table(flaky, None))[0]
    assert config["gap_k"] == 3
    assert isnan(config["pass_at_5"])
    assert config["pass_hat_2"] == approx(1 / 3)
    assert config["flakiness_gap"] == approx(1 - 2 / 3)
    assert config["reliability_gap"] == approx(2 / 3)


def test_gap_k_is_not_shrunk_by_a_short_cell() -> None:
    records = [run(case_id="c1", run_number=i) for i in (1, 2, 3)]
    records += [run(case_id="c2", run_number=1)]
    config = config_table(records, cell_table(records, None))[0]
    assert config["gap_k"] == 3
    assert config["reliability_gap"] == 0.0
