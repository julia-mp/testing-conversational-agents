"""Would n=3 runs per cell have supported the same conclusions as n=5?

Answers the provisioning question for the main experiment by re-analysing the
frozen pilot at a reduced run count. Three readings, in increasing order of how
far they generalise:

1. TIE COLLAPSE. The signed-rank test is paired over test cases, and its unit is
   a per-case rate over n runs. At n=5 that rate takes 6 values, at n=3 only 4,
   so more case-level differences land on exactly zero - and Wilcoxon discards
   zero differences. With 9-12 cases the effective sample can fall below the
   point where p < 0.05 is reachable at all, whatever the true effect. This is a
   floor effect, not a precision loss, so it is reported first.

2. DECISION REVERSAL. For every configuration pair, every (10 x 10) combination
   of 3-subsets is scored and its verdict compared to the n=5 verdict. Reported
   as the rate at which the conclusion changes, split into losing a real
   separation and inventing one.

3. VARIANCE COMPONENTS. Run-to-run variance against case-to-case variance, and
   the standard error of a configuration mean as a function of n. This is the
   only part that does not depend on the pilot's configurations, so it is what
   transfers to the regressed prompts the pilot never ran.

4. ESTIMATE SPREAD AND ORDERING. The config-level numbers the thesis reports
   - pass rate, pass^2, pass^3 - recomputed with 3 runs drawn per cell: how far
   they scatter around the n=5 value, and how often the ordering between
   configurations survives. Wilcoxon is not involved, so this is the reading
   that covers pass^k.

CAVEAT that applies to all four: every n=5 cell in the pilot is a BASELINE
prompt. Differences here are model-family gaps, which are larger than the mean
shifts a planted regression produces. Read the output as a lower bound on the
cost of n=3.

    uv run python scripts/analysis/subsampling_analysis.py
    uv run python scripts/analysis/subsampling_analysis.py --group ledgercore
"""

import argparse
import csv
import random
import statistics
import sys
import warnings
from itertools import combinations
from math import isnan, nan, sqrt
from pathlib import Path

from scipy.stats import wilcoxon

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_measures_spec
from metrics.config import load_metrics_config
from metrics.dataset import load_run_records
from metrics.estimators import pass_hat_k_estimate
from metrics.measures import add_measures
from metrics.pricing import load_pricing

DEFAULT_OUT = ROOT / "storage" / "metrics" / "subsampling"

ALPHA = 0.05
FULL_N = 5
SUB_N = 3

# The incident lanes were generated in two batches by model; only the merged
# set was evaluated, so that is the one read here (6 configurations, 9 cases).
GROUPS = {
    "ledgercore": ["f1_ledgercore"],
    "prisma": ["f1_prisma"],
    "incident_investigator": ["f1_incident_complete"],
}

# Per-run measures the comparison is run over. `passed` is the functional
# metric and the one tie collapse threatens; the rest are continuous drift
# measures, included because they are expected to behave differently - a
# continuous measure almost never ties, so it loses precision at n=3 without
# losing the test itself.
CANDIDATE_METRICS = ("passed", "response_words", "n_tool_calls", "field_coverage")

# Config-level estimators for the fourth reading, as (label, k) of pass^k.
# pass^1 is the pass rate. At n=3, pass^3 is the all-pass cell fraction: still
# unbiased for the same target as the n=5 pass^3, but each cell is 0 or 1.
ESTIMATORS = (("pass_rate", 1), ("pass_hat_2", 2), ("pass_hat_3", 3))
N_DRAWS = 2000
SEED = 0


# ---------------------------------------------------------------- cell building


def build_cells(records: list[dict], metric: str) -> dict[tuple[str, str], list[float]]:
    """(version, case) -> the metric's value on each of the cell's runs.

    Runs are ordered by run_number so a subset of run indices means the same
    thing in every cell. Returns {} when the metric is not measurable for this
    agent, so the caller can skip it rather than analyse a column of None.
    """
    cells: dict[tuple[str, str], list[tuple[int, float]]] = {}
    for record in records:
        value = record.get(metric)
        if value is None:
            return {}
        key = (record["version"], record["case_id"])
        cells.setdefault(key, []).append((record["run_number"], float(value)))
    return {key: [v for _, v in sorted(runs)] for key, runs in cells.items()}


def subset_mean(values: list[float], subset: tuple[int, ...]) -> float:
    return sum(values[i] for i in subset) / len(subset)


# ------------------------------------------------------------------- the test


def min_attainable_p(effective_n: int) -> float:
    """Smallest two-sided p the exact signed-rank test can produce at this N.

    With m non-zero pairs the most extreme outcome - every difference sharing a
    sign - has probability 1/2^m in each tail. Below m=6 that floor sits above
    0.05, so the comparison cannot reach significance no matter how large the
    effect is. This is what makes tie collapse a floor effect rather than a
    precision loss.
    """
    if effective_n < 1:
        return nan
    return min(1.0, 2.0 / (2**effective_n))


def signed_rank(differences: list[float]) -> tuple[float, int, int]:
    """(p-value, effective N, sign) for one paired comparison.

    Zero differences are dropped, which is what `zero_method="wilcox"` does and
    what makes the effective N worth reporting separately. Sign is taken from
    the sum of the non-zero differences: +1 favours the first configuration.
    Returns NaN and sign 0 when nothing is left to test.
    """
    non_zero = [d for d in differences if d != 0]
    effective_n = len(non_zero)
    if effective_n == 0:
        return nan, 0, 0
    total = sum(non_zero)
    sign = 1 if total > 0 else (-1 if total < 0 else 0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = wilcoxon(non_zero, zero_method="wilcox", alternative="two-sided")
    return float(result.pvalue), effective_n, sign


def verdict(p_value: float, sign: int) -> str:
    """The decision a reader would take from one comparison."""
    if isnan(p_value) or p_value >= ALPHA:
        return "ns"
    return "a_higher" if sign > 0 else "b_higher"


def differences(
    cells: dict[tuple[str, str], list[float]],
    case_ids: list[str],
    version_a: str,
    version_b: str,
    subset_a: tuple[int, ...],
    subset_b: tuple[int, ...],
) -> list[float]:
    """Per-case difference between two configurations, at the given subsets.

    The two subsets are chosen independently because runs are not paired across
    configurations - each was sampled on its own, so "if I had only run 3" is a
    separate draw on each side.
    """
    return [
        subset_mean(cells[(version_a, case_id)], subset_a)
        - subset_mean(cells[(version_b, case_id)], subset_b)
        for case_id in case_ids
    ]


# ------------------------------------------------------------------- analyses


def compare_pair(
    cells: dict[tuple[str, str], list[float]],
    case_ids: list[str],
    version_a: str,
    version_b: str,
) -> dict:
    """One configuration pair at n=5, and over all 3-subset combinations."""
    full = tuple(range(FULL_N))
    subsets = list(combinations(range(FULL_N), SUB_N))

    diffs_full = differences(cells, case_ids, version_a, version_b, full, full)
    p_full, eff_full, sign_full = signed_rank(diffs_full)
    ref = verdict(p_full, sign_full)

    verdicts, effectives, p_values, signs = [], [], [], []
    for subset_a in subsets:
        for subset_b in subsets:
            diffs = differences(
                cells, case_ids, version_a, version_b, subset_a, subset_b
            )
            p_sub, eff_sub, sign_sub = signed_rank(diffs)
            verdicts.append(verdict(p_sub, sign_sub))
            effectives.append(eff_sub)
            p_values.append(p_sub)
            signs.append(sign_sub)

    total = len(verdicts)
    agree = sum(1 for v in verdicts if v == ref)
    significant = [v for v in verdicts if v != "ns"]
    return {
        "version_a": version_a,
        "version_b": version_b,
        "n_cases": len(case_ids),
        "median_diff_n5": statistics.median(diffs_full),
        # n=5 reference
        "p_n5": p_full,
        "effective_n_n5": eff_full,
        "min_attainable_p_n5": min_attainable_p(eff_full),
        "verdict_n5": ref,
        # tie collapse
        "effective_n_n3_mean": statistics.mean(effectives),
        "effective_n_n3_min": min(effectives),
        "subsets_below_p_floor": sum(
            1 for e in effectives if min_attainable_p(e) > ALPHA
        )
        / total,
        # decision reversal
        "n_subsets": total,
        "agreement_rate": agree / total,
        "sign_agreement": (
            sum(1 for s in signs if s == sign_full) / total if sign_full else nan
        ),
        "power_retention": (
            len(significant) / total if ref != "ns" else nan
        ),
        "false_separation": (
            len(significant) / total if ref == "ns" else nan
        ),
        "sign_flips_significant": sum(
            1 for v in verdicts if v != "ns" and v != ref and ref != "ns"
        )
        / total,
        "median_p_n3": statistics.median(
            [p for p in p_values if not isnan(p)] or [nan]
        ),
    }


def variance_components(
    cells: dict[tuple[str, str], list[float]], version: str
) -> dict:
    """Run-to-run against case-to-case variance for one configuration.

    The configuration mean is an average over C cases of an average over n runs,
    so its standard error is sqrt(s2_case / C + s2_run / (C * n)). Only the
    second term depends on n, and it is already divided by C - which is why
    adding cases usually buys more than adding runs, and why this ratio, not the
    subsampling, is what should drive the provisioning decision.
    """
    cell_values = {case: v for (ver, case), v in cells.items() if ver == version}
    cell_means = [statistics.mean(v) for v in cell_values.values()]
    n_cases = len(cell_means)
    s2_run = statistics.mean(
        [statistics.variance(v) for v in cell_values.values() if len(v) > 1]
    )
    s2_case = statistics.variance(cell_means) if n_cases > 1 else nan

    def se(n: int) -> float:
        return sqrt(max(s2_case, 0.0) / n_cases + s2_run / (n_cases * n))

    return {
        "version": version,
        "n_cases": n_cases,
        "sd_run": sqrt(s2_run),
        "sd_case": sqrt(max(s2_case, 0.0)),
        "run_variance_share": s2_run / (s2_run + s2_case) if s2_run + s2_case else nan,
        "se_n3": se(3),
        "se_n5": se(5),
        "se_ratio_3_over_5": se(3) / se(5) if se(5) else nan,
        # How many extra cases at n=3 buy back the precision n=5 gave, holding
        # the configuration's standard error fixed. The generation budget per
        # case falls 40% at n=3, so this is the exchange rate the trade-off
        # actually turns on.
        "cases_at_n3_matching_se_n5": (
            (s2_case + s2_run / 3) / (se(5) ** 2) if se(5) else nan
        ),
    }


def config_estimate(
    cells: dict[tuple[str, str], list[float]],
    case_ids: list[str],
    version: str,
    k: int,
    subsets: dict[str, tuple[int, ...]] | None = None,
) -> float:
    """Mean over cells of pass^k, on all runs or on one subset per cell."""
    estimates = []
    for case_id in case_ids:
        runs = cells[(version, case_id)]
        if subsets is not None:
            runs = [runs[i] for i in subsets[case_id]]
        estimates.append(pass_hat_k_estimate(len(runs), int(sum(runs)), k))
    return statistics.mean(estimates)


def estimate_stability(
    label: str,
    cells: dict[tuple[str, str], list[float]],
    case_ids: list[str],
    versions: list[str],
) -> tuple[list[dict], list[dict]]:
    """Config-level pass^k at n=3 against n=5: spread, and ordering kept.

    Each draw picks a 3-subset independently in every cell - cells were sampled
    on their own, so there is no reason for run 2 of one case to travel with
    run 2 of another. The 10^(cells) combinations are sampled, not enumerated,
    with a fixed seed.

    Returns (one row per configuration and estimator, one row per estimator).
    """
    rng = random.Random(SEED)
    all_subsets = list(combinations(range(FULL_N), SUB_N))
    draws = [
        {
            version: {case_id: rng.choice(all_subsets) for case_id in case_ids}
            for version in versions
        }
        for _ in range(N_DRAWS)
    ]

    estimate_rows, ordering_rows = [], []
    for name, k in ESTIMATORS:
        full = {v: config_estimate(cells, case_ids, v, k) for v in versions}
        sub = [
            {v: config_estimate(cells, case_ids, v, k, draw[v]) for v in versions}
            for draw in draws
        ]
        for version in versions:
            values = [s[version] for s in sub]
            estimate_rows.append(
                {
                    "group": label,
                    "estimator": name,
                    "version": version,
                    "value_n5": full[version],
                    "n3_mean": statistics.mean(values),
                    "n3_sd": statistics.pstdev(values),
                    "n3_min": min(values),
                    "n3_max": max(values),
                }
            )

        # Only pairs n=5 orders strictly can be kept or reversed.
        ordered = [(a, b) for a in versions for b in versions if full[a] > full[b]]
        kept = tied = reversed_ = 0
        for s in sub:
            for a, b in ordered:
                if s[a] > s[b]:
                    kept += 1
                elif s[a] == s[b]:
                    tied += 1
                else:
                    reversed_ += 1
        total = len(ordered) * len(sub)
        best = max(full.values())
        leaders = {v for v in versions if full[v] == best}
        leader_kept = sum(
            1 for s in sub if leaders & {v for v in versions if s[v] == max(s.values())}
        )
        ordering_rows.append(
            {
                "group": label,
                "estimator": name,
                "n_draws": len(sub),
                "mean_n3_sd": statistics.mean(
                    r["n3_sd"] for r in estimate_rows[-len(versions) :]
                ),
                "max_n3_sd": max(r["n3_sd"] for r in estimate_rows[-len(versions) :]),
                "ordered_pairs_n5": len(ordered),
                "order_kept": kept / total if total else nan,
                "order_tied": tied / total if total else nan,
                "order_reversed": reversed_ / total if total else nan,
                "leader_kept": leader_kept / len(sub),
            }
        )
    return estimate_rows, ordering_rows


# --------------------------------------------------------------------- driver


def load_group(experiments: list[str], config_path: str | None) -> list[dict]:
    """Joined, measured records for every experiment in a group."""
    records = []
    for name in experiments:
        config = load_metrics_config(name, config_path)
        spec = load_measures_spec(config.agent)
        records += add_measures(load_run_records(config), spec, load_pricing())
    return records


def analyse_group(
    label: str, records: list[dict]
) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    versions = sorted({r["version"] for r in records})
    case_ids = sorted({r["case_id"] for r in records})
    print(f"\n[{label}] {len(versions)} configurations x {len(case_ids)} cases")

    pair_rows, variance_rows = [], []
    estimate_rows, ordering_rows = [], []
    for metric in CANDIDATE_METRICS:
        cells = build_cells(records, metric)
        if not cells:
            continue
        if any(len(v) != FULL_N for v in cells.values()):
            print(f"[{label}] skipping {metric}: not every cell has {FULL_N} runs")
            continue
        # A measure the agent never varies (an agent with no tools) has nothing
        # to compare, and every spread statistic on it is 0/0.
        if len({v for values in cells.values() for v in values}) < 2:
            print(f"[{label}] skipping {metric}: constant across the whole grid")
            continue
        if metric == "passed":
            estimate_rows, ordering_rows = estimate_stability(
                label, cells, case_ids, versions
            )
        for version_a, version_b in combinations(versions, 2):
            pair_rows.append(
                {"group": label, "metric": metric}
                | compare_pair(cells, case_ids, version_a, version_b)
            )
        for version in versions:
            variance_rows.append(
                {"group": label, "metric": metric} | variance_components(cells, version)
            )
    return pair_rows, variance_rows, estimate_rows, ordering_rows


# --------------------------------------------------------------------- report


def _fmt(value) -> str:
    if isinstance(value, float):
        return "  n/a" if isnan(value) else f"{value:6.3f}"
    return str(value)


def report_metric(rows: list[dict], variance: list[dict], metric: str) -> None:
    pairs = [r for r in rows if r["metric"] == metric]
    if not pairs:
        return
    separated = [r for r in pairs if r["verdict_n5"] != "ns"]
    unresolved = [r for r in pairs if r["verdict_n5"] == "ns"]

    print(f"\n  --- {metric} ---")
    print(
        f"  at n=5: {len(separated)}/{len(pairs)} configuration pairs separate "
        f"(p < {ALPHA})"
    )

    n_cases = pairs[0]["n_cases"]
    eff5 = statistics.mean(r["effective_n_n5"] for r in pairs)
    eff3 = statistics.mean(r["effective_n_n3_mean"] for r in pairs)
    floored = statistics.mean(r["subsets_below_p_floor"] for r in pairs)
    floored_n5 = sum(1 for r in pairs if r["min_attainable_p_n5"] > ALPHA)
    print(
        f"  tie collapse : effective N {eff5:.1f}/{n_cases} at n=5 -> {eff3:.1f} "
        f"at n=3; {floored:.0%} of 3-subsets fall below the p<{ALPHA} floor"
    )
    if floored_n5:
        print(
            f"                 (already at n=5, {floored_n5}/{len(pairs)} pairs are "
            f"below that floor: too few cases differ to ever reach p<{ALPHA})"
        )

    if separated:
        retention = statistics.mean(r["power_retention"] for r in separated)
        flips = statistics.mean(r["sign_flips_significant"] for r in separated)
        print(
            f"  power        : {retention:.0%} of 3-subsets keep a separation "
            f"n=5 found ({flips:.1%} of those point the wrong way)"
        )
    if unresolved:
        false_rate = statistics.mean(r["false_separation"] for r in unresolved)
        print(
            f"  false signal : {false_rate:.1%} of 3-subsets claim a separation "
            f"n=5 did not find"
        )

    var = [v for v in variance if v["metric"] == metric]
    # A configuration that never fails has no variance to apportion (0/0).
    var = [v for v in var if not isnan(v["run_variance_share"])]
    if var:
        share = statistics.mean(v["run_variance_share"] for v in var)
        ratio = statistics.mean(v["se_ratio_3_over_5"] for v in var)
        extra = statistics.mean(v["cases_at_n3_matching_se_n5"] for v in var)
        print(
            f"  variance     : {share:.0%} of variance is run-to-run; "
            f"SE(n=3)/SE(n=5) = {ratio:.2f}; "
            f"{extra:.1f} cases at n=3 match SE(n=5) on {var[0]['n_cases']}"
        )

    worst = sorted(separated, key=lambda r: r["power_retention"])[:3]
    if worst:
        print("  weakest separations n=5 found (most at risk at n=3):")
        for row in worst:
            print(
                f"    {row['version_a']} vs {row['version_b']}: "
                f"p={_fmt(row['p_n5'])} median_diff={_fmt(row['median_diff_n5'])} "
                f"-> kept by {row['power_retention']:.0%} of 3-subsets"
            )


def report_ordering(rows: list[dict]) -> None:
    if not rows:
        return
    print(f"\n  --- config-level estimates, {SUB_N} of {FULL_N} runs per cell ---")
    for row in rows:
        print(
            f"  {row['estimator']:<10} : SD around n=5 value {row['mean_n3_sd']:.3f} "
            f"(worst config {row['max_n3_sd']:.3f}); of {row['ordered_pairs_n5']} "
            f"ordered pairs {row['order_kept']:.0%} kept, {row['order_tied']:.0%} "
            f"tied, {row['order_reversed']:.0%} reversed; leader kept "
            f"{row['leader_kept']:.0%}"
        )


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"[wrote] {path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--group",
        action="append",
        choices=sorted(GROUPS),
        help="Agent group to analyse (repeatable; default: all)",
    )
    parser.add_argument("--config", default=None, help="Metrics config yaml")
    parser.add_argument("--out", default=None, help=f"Output dir ({DEFAULT_OUT})")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    out = Path(args.out) if args.out else DEFAULT_OUT
    groups = args.group or sorted(GROUPS)

    all_pairs, all_variance, all_estimates, all_ordering = [], [], [], []
    for label in groups:
        records = load_group(GROUPS[label], args.config)
        pairs, variance, estimates, ordering = analyse_group(label, records)
        all_pairs += pairs
        all_variance += variance
        all_estimates += estimates
        all_ordering += ordering
        for metric in CANDIDATE_METRICS:
            report_metric(pairs, variance, metric)
        report_ordering(ordering)

    print(
        f"\nEvery configuration above is a BASELINE prompt: these separations are "
        f"model-family gaps,\nwhich are wider than a planted regression's mean "
        f"shift. Treat the n=3 cost as a lower bound."
    )
    write_csv(out / "pairs.csv", all_pairs)
    write_csv(out / "variance.csv", all_variance)
    write_csv(out / "estimates.csv", all_estimates)
    write_csv(out / "ordering.csv", all_ordering)


if __name__ == "__main__":
    main()
