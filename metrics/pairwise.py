"""Pairwise comparison over a frozen run set, to break MCQ ties.

The MCQ judge only separates versions differing by at least one rung; where two
share a rung the ordinal is silent. This module finds those ties and asks a
pairwise judge to resolve them, writing rows a Bradley-Terry fit can consume.

A tie is scoped to one (case, dimension); versions are grouped by MEDIAN rung across
the cell's runs, since a mode over a handful of runs is often ambiguous (2-2-1).
"""

import statistics
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_test_cases
from evaluators.judges.comparison import ComparisonDimension, ComparisonJudge


def mcq_ordinals(records: list[dict]) -> dict[tuple[str, str, str], dict[int, int]]:
    """Stored MCQ rungs, keyed (case_id, dimension, version) -> {run_number: ordinal}.

    Unanswered questions carry ordinal None and are dropped: kept as 0 they would
    read as the worst rung rather than as absence of measurement.
    """
    out: dict[tuple[str, str, str], dict[int, int]] = defaultdict(dict)
    for record in records:
        mcq = (record.get("judge_details") or {}).get("mcq") or {}
        for question in mcq.get("questions") or []:
            if question.get("ordinal") is None:
                continue
            key = (record["case_id"], question["id"], record["version"])
            out[key][record["run_number"]] = question["ordinal"]
    return dict(out)


def tied_groups(
    ordinals: dict[tuple[str, str, str], dict[int, int]],
    min_runs: int = 1,
) -> dict[tuple[str, str, float], list[str]]:
    """Group versions that share a median rung, keyed (case_id, dimension, median).

    Groups of one are dropped: nothing is tied with itself. `min_runs` excludes a
    version whose cell has too few answered runs for its median to mean anything.
    """
    medians: dict[tuple[str, str, float], list[str]] = defaultdict(list)
    for (case_id, dimension, version), by_run in ordinals.items():
        if len(by_run) < min_runs:
            continue
        median = statistics.median(by_run.values())
        medians[(case_id, dimension, median)].append(version)
    return {key: sorted(v) for key, v in medians.items() if len(v) > 1}


def _dimensions_by_case(agent: str) -> dict[tuple[str, str], ComparisonDimension]:
    """Every MCQ question in the agent's suite, as a comparison dimension.

    The dimension text IS the question text, so both judges measure the same
    construct.
    """
    out = {}
    for case in load_test_cases(agent):
        spec = case.llm_judges.mcq if case.llm_judges else None
        for question in (spec.questions if spec else []):
            out[(case.id, question.id)] = ComparisonDimension(
                name=question.id, description=question.text
            )
    return out


def build_pairs(
    records: list[dict],
    agent: str,
    min_runs: int = 1,
    max_pairs_per_cell: int | None = None,
) -> list[dict]:
    """Every comparison to run: one per (case, dimension, version pair, run).

    Runs are paired by run_number rather than crossed, keeping the count linear
    instead of quadratic; run_number is just an index into repeated draws.
    """
    ordinals = mcq_ordinals(records)
    dimensions = _dimensions_by_case(agent)
    responses = {
        (r["case_id"], r["version"], r["run_number"]): r.get("response") for r in records
    }

    pairs = []
    for (case_id, dimension, median), versions in sorted(tied_groups(ordinals, min_runs).items()):
        spec = dimensions.get((case_id, dimension))
        if spec is None:
            # stored rows still carry this question but the suite no longer
            # defines it, so there is no dimension text to compare on
            continue
        for version_a, version_b in combinations(versions, 2):
            shared_runs = sorted(
                set(ordinals[(case_id, dimension, version_a)])
                & set(ordinals[(case_id, dimension, version_b)])
            )
            if max_pairs_per_cell is not None:
                shared_runs = shared_runs[:max_pairs_per_cell]
            for run_number in shared_runs:
                response_a = responses.get((case_id, version_a, run_number))
                response_b = responses.get((case_id, version_b, run_number))
                if not response_a or not response_b:
                    continue
                pairs.append({
                    "case_id": case_id,
                    "dimension": dimension,
                    "version_a": version_a,
                    "version_b": version_b,
                    "run_number": run_number,
                    "tied_median_rung": median,
                    "rung_a": ordinals[(case_id, dimension, version_a)][run_number],
                    "rung_b": ordinals[(case_id, dimension, version_b)][run_number],
                    "_spec": spec,
                    "_response_a": response_a,
                    "_response_b": response_b,
                })
    return pairs


def run_comparisons(
    pairs: list[dict],
    judge: ComparisonJudge,
    on_progress=None,
) -> list[dict]:
    """Judge every pair and return the comparison rows.

    The verdict frame is "version_b relative to version_a" on the dimension.
    Two judge calls per pair (both orderings).
    """
    rows = []
    for index, pair in enumerate(pairs, 1):
        result = judge.compare(
            pair["_spec"], a=pair["_response_a"], b=pair["_response_b"]
        )
        row = {k: v for k, v in pair.items() if not k.startswith("_")}
        row.update({
            "verdict": result.verdict,
            "magnitudes": result.magnitudes,
            "reasonings": result.reasonings,
            "orderings_failed": result.n_failed,
            "orderings_disagreed": result.disagreed,
            "judge_model": judge.model,
            "template_version": judge.template_version,
            "strategy": judge.strategy_name,
            "threshold": judge.threshold,
        })
        rows.append(row)
        if on_progress:
            on_progress(index, len(pairs), row)
    return rows


def summarize(rows: list[dict]) -> dict:
    """Counts worth seeing before trusting any ranking built from these rows.

    `disagreed` and `failed` are quality signals on the judge, not the versions:
    a high disagreement rate means it is position-sensitive on this dimension and
    its verdicts should not be pooled into a ranking.
    """
    per_dimension: dict[str, dict] = defaultdict(
        lambda: {"comparisons": 0, "more": 0, "same": 0, "less": 0,
                 "disagreed": 0, "failed": 0}
    )
    for row in rows:
        bucket = per_dimension[row["dimension"]]
        bucket["comparisons"] += 1
        bucket[row["verdict"]] += 1
        bucket["disagreed"] += int(row["orderings_disagreed"])
        bucket["failed"] += int(row["orderings_failed"] > 0)
    return {
        "comparisons": len(rows),
        "judge_calls": 2 * len(rows),
        "versions": len({v for row in rows for v in (row["version_a"], row["version_b"])}),
        "per_dimension": dict(per_dimension),
    }
