import csv
from math import isnan

import pytest
from pytest import approx
from scipy.stats import PermutationMethod, wilcoxon

from metrics.comparisons import (
    Comparison,
    ExperimentPlan,
    analyse_experiment,
    experiment_plans,
    holm_adjust,
    load_cells,
    load_plan,
    min_attainable_p,
    signed_rank_exact,
)
from run_comparisons import main


def make_cells(columns: dict[str, dict[str, dict[str, object]]]) -> dict:
    """Cells from {version: {case_id: {metric: value}}}, as csv strings like the file."""
    return {
        version: {
            case_id: {key: "" if value is None else str(value) for key, value in row.items()}
            for case_id, row in by_case.items()
        }
        for version, by_case in columns.items()
    }


def one_comparison(primary=("pass_rate",), secondary=()) -> ExperimentPlan:
    return ExperimentPlan(
        "exp",
        "agent",
        (Comparison("baseline_vs_prompt", "a", "b"),),
        primary,
        secondary,
    )


def test_signed_rank_worked_example_with_tied_ranks_and_a_zero():
    result = signed_rank_exact([-1 / 3, -2 / 3, 1 / 3, -1.0, 0.0, -1 / 3])

    assert result["n_nonzero"] == 5
    assert result["w_plus"] == 2
    assert result["w_minus"] == 13


def test_signed_rank_matches_scipy_exact_without_ties():
    differences = [0.5, -1.2, 2.3, 3.1, 4.4, -5.6, 6.7, 7.9, 9.1]

    expected = wilcoxon(differences, method="exact").pvalue

    assert signed_rank_exact(differences)["p_value"] == approx(expected)


def test_signed_rank_matches_exhaustive_permutation_with_ties():
    differences = [1.0, 1.0, 1.0, -1.0, 2.0, 2.0, -2.0, 3.0, 3.0, 4.0]

    expected = wilcoxon(
        differences, method=PermutationMethod(n_resamples=2**len(differences))
    ).pvalue

    assert signed_rank_exact(differences)["p_value"] == approx(expected)


def test_signed_rank_p_floor_by_number_of_non_zero_differences():
    assert signed_rank_exact([1.0] * 5)["p_value"] == approx(0.0625)
    assert signed_rank_exact([1.0] * 6)["p_value"] == approx(0.03125)
    assert min_attainable_p(5) == approx(0.0625)
    assert min_attainable_p(8) == approx(0.0078125)


def test_signed_rank_all_zero_differences_give_p_one():
    assert signed_rank_exact([0.0, 0.0])["p_value"] == 1.0
    assert signed_rank_exact([])["n_nonzero"] == 0


def test_holm_worked_example():
    p_values = [0.004, 0.009, 0.02, 0.03, 0.2, 0.6]

    adjusted = holm_adjust(p_values)

    assert adjusted == approx([0.024, 0.045, 0.08, 0.09, 0.4, 0.6])
    assert [p < 0.05 for p in adjusted] == [True, True, False, False, False, False]


def test_holm_keeps_input_order_and_caps_at_one():
    assert holm_adjust([0.9, 0.01, 0.5]) == approx([1.0, 0.03, 1.0])


def test_declared_plan_has_41_comparisons_per_metric():
    plans = experiment_plans(load_plan())

    sizes = {plan.experiment: len(plan.comparisons) for plan in plans}

    assert sizes == {
        # within-family 3 + cross-family strong 3 + cross-family small 3
        "model_prisma": 9,
        "prompt_prisma": 6,
        "model_ledgercore": 9,
        "prompt_ledgercore": 4,
        "model_incident": 9,
        "prompt_incident": 4,
    }


def test_declared_plan_changes_one_variable_per_comparison():
    plan = load_plan()
    for experiment in experiment_plans(plan):
        for comparison in experiment.comparisons:
            a, b = comparison.version_a, comparison.version_b
            if comparison.kind == "baseline_vs_prompt":
                model_a = next(m for m in plan.anchors if a.endswith(f"_{m}"))
                assert b.endswith(f"_{model_a}")
                assert f"_baseline_{model_a}" in a
                assert "_baseline_" not in b
            else:
                assert "_baseline_" in a and "_baseline_" in b


def test_float_noise_does_not_break_ties_between_pass_rate_differences():
    # 1 - 2/3 and 1/3 - 0 are the same difference but not the same float.
    cells = make_cells(
        {
            "a": {"c1": {"pass_rate": 2 / 3}, "c2": {"pass_rate": 0.0}, "c3": {"pass_rate": 0.0}},
            "b": {"c1": {"pass_rate": 1.0}, "c2": {"pass_rate": 1 / 3}, "c3": {"pass_rate": 1.0}},
        }
    )

    rows, _ = analyse_experiment(one_comparison(), cells, alpha=0.05)

    assert rows[0]["w_plus"] == 6
    assert rows[0]["p_value"] == approx(signed_rank_exact([1.0, 1.0, 2.0])["p_value"])


def test_log_metric_reads_as_proportional_change():
    cells = make_cells(
        {
            "a": {"c1": {"words": 100}, "c2": {"words": 1000}},
            "b": {"c1": {"words": 120}, "c2": {"words": 1200}},
        }
    )

    rows, _ = analyse_experiment(
        one_comparison(primary=("words",)), cells, alpha=0.05, log_metrics=["words"]
    )

    assert rows[0]["median_percent_change"] == approx(20.0, abs=1e-6)
    assert rows[0]["n_nonzero"] == 2
    assert rows[0]["rank_biserial"] == approx(1.0)


def test_missing_values_leave_the_pairing_and_are_counted():
    cells = make_cells(
        {
            "a": {"c1": {"m": 1.0}, "c2": {"m": None}, "c3": {"m": 1.0}},
            "b": {"c1": {"m": 2.0}, "c2": {"m": 2.0}},
        }
    )

    rows, _ = analyse_experiment(one_comparison(primary=("m",)), cells, alpha=0.05)

    assert rows[0]["n_cases"] == 1
    assert rows[0]["n_missing"] == 2


def test_holm_family_is_per_metric_and_keeps_declared_size_on_all_zero_comparisons():
    experiment = ExperimentPlan(
        "exp",
        "agent",
        (
            Comparison("within_family", "a", "b"),
            Comparison("within_family", "a", "same"),
        ),
        ("m", "other"),
        (),
    )
    cases = [f"c{i}" for i in range(8)]
    cells = make_cells(
        {
            "a": {c: {"m": 0.0, "other": 0.0} for c in cases},
            "b": {c: {"m": 1.0, "other": 0.0} for c in cases},
            "same": {c: {"m": 0.0, "other": 1.0} for c in cases},
        }
    )

    rows, _ = analyse_experiment(experiment, cells, alpha=0.05)

    moved = next(r for r in rows if r["metric"] == "m" and r["version_b"] == "b")
    tied = next(r for r in rows if r["metric"] == "m" and r["version_b"] == "same")
    assert moved["family_size"] == 2
    assert moved["p_holm"] == approx(2 * moved["p_value"])
    assert moved["significant"]
    assert tied["p_value"] == 1.0
    assert isnan(tied["rank_biserial"])
    assert not tied["could_reach_significance"]


def test_could_reach_significance_uses_the_strictest_holm_threshold():
    experiment = ExperimentPlan(
        "exp",
        "agent",
        tuple(Comparison("within_family", "a", "b") for _ in range(6)),
        ("m",),
        (),
    )
    for n_cases, reachable in ((7, False), (8, True)):
        cases = [f"c{i}" for i in range(n_cases)]
        cells = make_cells(
            {
                "a": {c: {"m": 0.0} for c in cases},
                "b": {c: {"m": 1.0} for c in cases},
            }
        )

        rows, _ = analyse_experiment(experiment, cells, alpha=0.05)

        assert rows[0]["could_reach_significance"] is reachable


def test_planned_version_absent_from_cells_raises():
    cells = make_cells({"a": {"c1": {"pass_rate": 1.0}}})

    with pytest.raises(ValueError, match="planned versions"):
        analyse_experiment(one_comparison(), cells, alpha=0.05)


def test_primary_metric_without_values_raises_and_secondary_is_skipped():
    cells = make_cells(
        {
            "a": {"c1": {"m": 1.0, "blank": None}},
            "b": {"c1": {"m": 2.0, "blank": None}},
        }
    )

    with pytest.raises(ValueError, match="primary metrics"):
        analyse_experiment(one_comparison(primary=("blank",)), cells, alpha=0.05)

    rows, skipped = analyse_experiment(
        one_comparison(primary=("m",), secondary=("blank",)), cells, alpha=0.05
    )
    assert [row["metric"] for row in rows] == ["m"]
    assert skipped == ["blank"]


def test_cli_writes_comparisons_next_to_the_cells(tmp_path):
    plan_path = tmp_path / "plan.yaml"
    plan_path.write_text(
        """
alpha: 0.05
within_family: [[strong, small]]
cross_family: []
anchors: []
agents:
  demo:
    prefix: de
    model_experiment: model_demo
    primary: [pass_rate]
""",
        encoding="utf-8",
    )
    experiment_dir = tmp_path / "metrics" / "model_demo"
    experiment_dir.mkdir(parents=True)
    with open(experiment_dir / "cells.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["version", "case_id", "pass_rate"])
        writer.writeheader()
        for index in range(6):
            writer.writerow(
                {"version": "de_baseline_strong", "case_id": f"c{index}", "pass_rate": 1.0}
            )
            writer.writerow(
                {"version": "de_baseline_small", "case_id": f"c{index}", "pass_rate": 0.0}
            )

    main(["--plan", str(plan_path), "--metrics-dir", str(tmp_path / "metrics")])

    assert len(load_cells(experiment_dir / "cells.csv")) == 2
    with open(experiment_dir / "comparisons.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]["version_a"] == "de_baseline_strong"
    assert float(rows[0]["p_holm"]) == approx(0.03125)
    assert rows[0]["significant"] == "True"
    assert (experiment_dir / "comparisons_meta.json").exists()


def test_cli_reports_missing_tables_before_writing(tmp_path):
    with pytest.raises(FileNotFoundError, match="make metrics"):
        main(["--metrics-dir", str(tmp_path)])
