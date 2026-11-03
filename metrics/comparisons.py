"""Planned paired comparisons: Wilcoxon signed-rank tests with a Holm correction.

The unit is the test case. A cell's runs are already reduced to one value per
(version, case) in `cells.csv`, so the runs of a cell never count as separate
observations. The plan itself lives in `experiments/comparisons.yaml`.

The p-value is the exact sign-flip distribution of the signed-rank statistic,
conditional on the observed ranks, rather than SciPy's. SciPy's exact method does
not accept ties or zeros, and a pass rate over 3 runs has few possible values, so
it would fall back to a normal approximation in most comparisons, and that
approximation is least reliable at the small effective N where significance is
decided. Computing it directly also makes it deterministic, with no resampling.
"""

import csv
import statistics
from dataclasses import dataclass
from math import exp, isnan, log, nan
from pathlib import Path

import yaml
from pydantic import BaseModel
from scipy.stats import rankdata

DEFAULT_PLAN_PATH = Path(__file__).resolve().parents[1] / "experiments" / "comparisons.yaml"

# 1 - 2/3 and 1/3 - 0 differ in the last bit, which would split a real tie between
# pass-rate differences into two ranks.
DIFFERENCE_DECIMALS = 9


class AgentPlan(BaseModel):
    prefix: str
    model_experiment: str
    prompt_experiment: str | None = None
    prompts: list[str] = []
    primary: list[str]
    secondary: list[str] = []


class ComparisonPlan(BaseModel):
    alpha: float
    log_metrics: list[str] = []
    within_family: list[tuple[str, str]]
    cross_family: list[tuple[str, str]]
    anchors: list[str]
    agents: dict[str, AgentPlan]


def load_plan(path: Path | str | None = None) -> ComparisonPlan:
    with open(path or DEFAULT_PLAN_PATH, "r", encoding="utf-8") as f:
        return ComparisonPlan(**yaml.safe_load(f))


@dataclass(frozen=True)
class Comparison:
    kind: str
    version_a: str
    version_b: str


@dataclass(frozen=True)
class ExperimentPlan:
    experiment: str
    agent: str
    comparisons: tuple[Comparison, ...]
    primary: tuple[str, ...]
    secondary: tuple[str, ...]


def experiment_plans(plan: ComparisonPlan) -> list[ExperimentPlan]:
    """Expand the declared plan into each experiment's comparisons."""
    plans = []
    for agent, spec in plan.agents.items():

        def version(prompt: str, model: str) -> str:
            return f"{spec.prefix}_{prompt}_{model}"

        def model_pairs(kind: str, pairs: list[tuple[str, str]]) -> list[Comparison]:
            return [
                Comparison(kind, version("baseline", a), version("baseline", b))
                for a, b in pairs
            ]

        experiments = [
            (
                spec.model_experiment,
                model_pairs("within_family", plan.within_family)
                + model_pairs("cross_family", plan.cross_family),
            )
        ]
        if spec.prompt_experiment:
            experiments.append(
                (
                    spec.prompt_experiment,
                    [
                        Comparison(
                            "baseline_vs_prompt",
                            version("baseline", anchor),
                            version(prompt, anchor),
                        )
                        for anchor in plan.anchors
                        for prompt in spec.prompts
                    ],
                )
            )
        plans.extend(
            ExperimentPlan(
                experiment,
                agent,
                tuple(comparisons),
                tuple(spec.primary),
                tuple(spec.secondary),
            )
            for experiment, comparisons in experiments
        )
    return plans


def signed_rank_exact(differences: list[float]) -> dict:
    """Two-sided exact signed-rank test over paired differences.

    Zero differences are dropped and tied absolute differences share their average
    rank. With nothing left to test the p-value is 1, not missing, so the comparison
    still counts towards its Holm family: the family size is fixed by the plan, not
    by how the results came out.
    """
    non_zero = [d for d in differences if d != 0]
    n = len(non_zero)
    if n == 0:
        return {"n_nonzero": 0, "w_plus": 0.0, "w_minus": 0.0, "p_value": 1.0}

    # Average ranks are multiples of 1/2, so doubling them gives integer sums.
    doubled_ranks = [round(2 * r) for r in rankdata([abs(d) for d in non_zero])]
    total = sum(doubled_ranks)

    # ways[s]: how many of the 2^n sign assignments give a positive rank sum of s.
    ways = [1] + [0] * total
    for rank in doubled_ranks:
        for s in range(total, rank - 1, -1):
            ways[s] += ways[s - rank]

    observed = sum(r for r, d in zip(doubled_ranks, non_zero) if d > 0)
    lower_tail = sum(ways[: observed + 1])
    upper_tail = sum(ways[observed:])
    return {
        "n_nonzero": n,
        "w_plus": observed / 2,
        "w_minus": (total - observed) / 2,
        "p_value": min(1.0, 2 * min(lower_tail, upper_tail) / 2**n),
    }


def min_attainable_p(n_nonzero: int) -> float:
    """Smallest two-sided p reachable with this many non-zero differences."""
    return min(1.0, 2.0 / 2**n_nonzero)


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input's order.

    An adjusted p below alpha is exactly a rejection by the step-down procedure.
    """
    m = len(p_values)
    adjusted = [0.0] * m
    running_max = 0.0
    for position, index in enumerate(sorted(range(m), key=lambda i: p_values[i])):
        running_max = max(running_max, min(1.0, (m - position) * p_values[index]))
        adjusted[index] = running_max
    return adjusted


def load_cells(path: Path) -> dict[str, dict[str, dict]]:
    """Read a `cells.csv` as version -> case_id -> row."""
    cells: dict[str, dict[str, dict]] = {}
    with open(path, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cells.setdefault(row["version"], {})[row["case_id"]] = row
    return cells


def _value(row: dict | None, metric: str) -> float:
    raw = row.get(metric) if row else None
    return float(raw) if raw not in (None, "") else nan


def _has_values(cells: dict[str, dict[str, dict]], metric: str) -> bool:
    return any(
        not isnan(_value(row, metric))
        for by_case in cells.values()
        for row in by_case.values()
    )


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else nan


def _compare(
    cells: dict[str, dict[str, dict]],
    comparison: Comparison,
    metric: str,
    use_log: bool,
) -> dict:
    """One comparison on one metric, before the family's Holm correction.

    A case missing from either side leaves the pairing and is counted in
    `n_missing`. Under `use_log`, so is a non-positive value.
    """
    a_cells, b_cells = cells[comparison.version_a], cells[comparison.version_b]
    case_ids = sorted(set(a_cells) | set(b_cells))

    a_values, b_values, differences = [], [], []
    for case_id in case_ids:
        a = _value(a_cells.get(case_id), metric)
        b = _value(b_cells.get(case_id), metric)
        if isnan(a) or isnan(b) or (use_log and (a <= 0 or b <= 0)):
            continue
        a_values.append(a)
        b_values.append(b)
        differences.append(round(log(b / a) if use_log else b - a, DIFFERENCE_DECIMALS))

    test = signed_rank_exact(differences)
    rank_total = test["w_plus"] + test["w_minus"]
    median_difference = _median(differences)
    return {
        "metric": metric,
        "comparison_kind": comparison.kind,
        "version_a": comparison.version_a,
        "version_b": comparison.version_b,
        "scale": "log_ratio" if use_log else "difference",
        "n_cases": len(differences),
        "n_missing": len(case_ids) - len(differences),
        **test,
        "median_a": _median(a_values),
        "median_b": _median(b_values),
        "median_difference": median_difference,
        "mean_difference": statistics.fmean(differences) if differences else nan,
        # Blank on the raw scale, where the difference already reads directly.
        "median_percent_change": (
            100 * (exp(median_difference) - 1)
            if use_log and differences
            else nan
        ),
        "rank_biserial": (
            (test["w_plus"] - test["w_minus"]) / rank_total if rank_total else nan
        ),
    }


def analyse_experiment(
    experiment: ExperimentPlan,
    cells: dict[str, dict[str, dict]],
    alpha: float,
    log_metrics: list[str] | tuple[str, ...] = (),
) -> tuple[list[dict], list[str]]:
    """Every planned comparison, Holm-corrected within each metric.

    Returns the rows and the secondary metrics skipped for having no values. A
    planned version or primary metric with no data raises: dropping it would silently
    shrink a pre-declared family.
    """
    planned = {
        version
        for comparison in experiment.comparisons
        for version in (comparison.version_a, comparison.version_b)
    }
    absent = sorted(planned - set(cells))
    if absent:
        raise ValueError(
            f"{experiment.experiment}: planned versions not in cells: {', '.join(absent)}"
        )
    empty_primary = [m for m in experiment.primary if not _has_values(cells, m)]
    if empty_primary:
        raise ValueError(
            f"{experiment.experiment}: primary metrics have no values: "
            f"{', '.join(empty_primary)}"
        )

    rows, skipped = [], []
    for role, metrics in (("primary", experiment.primary), ("secondary", experiment.secondary)):
        for metric in metrics:
            if not _has_values(cells, metric):
                skipped.append(metric)
                continue
            family = [
                _compare(cells, comparison, metric, metric in log_metrics)
                for comparison in experiment.comparisons
            ]
            adjusted = holm_adjust([row["p_value"] for row in family])
            size = len(family)
            for row, p_holm in zip(family, adjusted):
                rows.append(
                    {
                        "experiment": experiment.experiment,
                        "agent": experiment.agent,
                        "role": role,
                        **row,
                        "family_size": size,
                        "p_holm": p_holm,
                        "significant": p_holm < alpha,
                        "min_attainable_p": min_attainable_p(row["n_nonzero"]),
                        # False when Holm's strictest threshold is out of reach, so a
                        # null here says nothing about whether the versions differ.
                        "could_reach_significance": (
                            min_attainable_p(row["n_nonzero"]) < alpha / size
                        ),
                    }
                )
    return rows, skipped
