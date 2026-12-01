"""Judge calibration: human-human and judge-human agreement per judge.

A judge is one agent's checkeval judge or its mcq judge, 6 in all, calibrated as
a unit with one statistic over every criterion it asks: Fleiss' kappa over all
units for checkeval, and for mcq the ordinal alpha computed within each
criterion and averaged by unit count, since alpha pooled across criteria is
inflated by the gap between them. The pooled mcq alpha and a per-criterion
breakdown are printed as diagnostics. The statistics and the reasoning behind
them are in `metrics.agreement`; the history is in docs/judge_calibration.md.

Three files per agent go in:

* storage/label_studio/<agent>/annotations.jsonl - human labels, written by
  consolidate_annotations.py
* storage/label_studio/<agent>/key.jsonl - the calibration/validation split
* storage/processed/calib_<agent>_judge_<setting>.jsonl - judge verdicts on the
  calibration half; the validation run is `..._<setting>_validation.jsonl`, so
  it cannot overwrite them

Only the calibration half is read until the final validation run. The validation
half is read once, by the winning setting, after judge prompts are frozen.

The score of a thinking setting is the unweighted mean of judge-human agreement
over the 6 judges. The higher score wins, and `low` wins if the two differ by
less than TIE_MARGIN.
"""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

from export_label_studio import item_id, question_id
from push_label_studio import EXPORT_DIR

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_judge_catalog
from metrics.agreement import (
    Ratings,
    binarize_gate,
    by_criterion,
    fleiss_kappa,
    judge_vs_consensus,
    krippendorff_alpha,
    leave_one_out,
    per_criterion_alpha,
    percent_agreement,
)

JUDGE_DIR = ROOT / "storage" / "processed"

# agent directory -> short name in the judge output files
AGENTS = {
    "ledgercore": "ledgercore",
    "prisma": "prisma",
    "incident_investigator": "incident",
}
JUDGE_TYPES = ("checkeval", "mcq")
SETTINGS = ("default", "low")
SPLITS = ("calibration", "validation")
TIE_MARGIN = 0.05
N_RATERS = 5


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


# split


def load_key(agent: str, labels: Path = EXPORT_DIR) -> dict[str, dict]:
    """key.jsonl rows by item_id."""
    return {row["item_id"]: row for row in load_jsonl(labels / agent / "key.jsonl")}


def in_split(rows: list[dict], key: dict[str, dict], split: str) -> list[dict]:
    """The annotation rows whose item belongs to `split`."""
    return [row for row in rows if key[row["item_id"]]["split"] == split]


# human ratings


# Annotator ids that fill another annotator's slot. On Incident, u11 annotated the
# items u15 left when the server went down (2026-11-07); the two never rate the same
# item, so they are one rater slot. Kept apart, leave-one-out would count six
# annotators, each held out over a partial item set.
SLOT_OF = {11: 15}


def human_ratings(rows: list[dict], judge_type: str, catalog) -> Ratings:
    """One judge's ratings: {(item_id, criterion): {annotator slot: label}}.

    Selected by source criterion, the id judges.yaml knows, so the pooled
    `caveat` counts as mcq.
    """
    asked = {entry.id for entry in getattr(catalog, judge_type)}
    ratings: Ratings = {}
    for row in rows:
        if row["source_criterion"] in asked:
            unit = (row["item_id"], row["criterion"])
            rater = f"u{SLOT_OF.get(row['annotator'], row['annotator'])}"
            if rater in ratings.get(unit, {}):
                raise ValueError(f"Two annotators share slot {rater} on unit {unit!r}")
            ratings.setdefault(unit, {})[rater] = row["label"]
    return ratings


def complete_units(ratings: Ratings, n_raters: int) -> tuple[Ratings, list]:
    """Units rated by exactly `n_raters` annotators, and the units dropped.

    Only Fleiss needs this. The dropped units come back so they can be reported.
    """
    complete = {u: r for u, r in ratings.items() if len(r) == n_raters}
    return complete, [u for u in ratings if u not in complete]


# judge verdicts


def judge_labels(path: Path, judge_type: str, agent: str) -> dict:
    """The judge's label per unit: {(item_id, criterion): label}.

    A criterion the judge did not answer is left out rather than scored as a
    fail: `judge_vs_consensus` then raises on it, so a missing verdict is seen
    instead of read as disagreement.
    """
    labels = {}
    for row in load_jsonl(path):
        details = (row.get("judge_details") or {}).get(judge_type)
        if details is None:
            continue
        if judge_type == "checkeval":
            for criterion in details.get("criteria", []):
                if criterion["answered"]:
                    labels[(item_id(row), criterion["id"])] = criterion["passed"]
        else:
            for question in details.get("questions", []):
                if question["error"] is None:
                    labels[(item_id(row), question_id(agent, question["id"]))] = question["ordinal"]
    return labels


# agreement


def statistic(ratings: Ratings, judge_type: str) -> float:
    if judge_type == "checkeval":
        return fleiss_kappa(ratings)
    return per_criterion_alpha(ratings, level="ordinal")


def criterion_diagnostic(human: Ratings, pairs: Ratings) -> dict:
    """Per-criterion breakdown of an mcq judge; reported, never scored.

    Alpha within the criterion (human-human and judge-human), exact and
    within-one-rung agreement with the consensus, and the signed offset
    judge - consensus, which separates a biased judge from a noisy one.
    """
    humans = by_criterion(human)
    results = {}
    for criterion, sub in sorted(by_criterion(pairs).items()):
        offsets = [p["judge"] - p["consensus"] for p in sub.values()]
        results[criterion] = {
            "n_units": len(sub),
            "human_human": krippendorff_alpha(humans[criterion], level="ordinal"),
            "judge_human": krippendorff_alpha(sub, level="ordinal"),
            "exact": sum(o == 0 for o in offsets) / len(offsets),
            "within_one": sum(abs(o) <= 1 for o in offsets) / len(offsets),
            "offsets": dict(sorted(Counter(offsets).items())),
        }
    return results


def judge_agreement(human: Ratings, judge: dict, judge_type: str) -> dict:
    """One judge's unit counts and its human-human and judge-human agreement.

    With no unit to score every number is NaN, which `choose_setting` refuses.
    """
    dropped = []
    if judge_type == "checkeval":
        human, dropped = complete_units(human, N_RATERS)

    pairs, no_consensus = judge_vs_consensus(human, judge)
    counts = {"n_units": len(pairs), "n_dropped": len(dropped), "n_no_consensus": len(no_consensus)}
    if not pairs:
        nan = float("nan")
        return {**counts, "human_human": nan, "human_human_pct": nan,
                "judge_human": nan, "judge_human_pct": nan, "loo": {},
                "human_human_pooled": nan, "judge_human_pooled": nan, "criteria": {}}

    result = {
        **counts,
        "human_human": statistic(human, judge_type),
        "human_human_pct": percent_agreement(human),
        "judge_human": statistic(pairs, judge_type),
        "judge_human_pct": percent_agreement(pairs),
    }
    result["loo"] = leave_one_out(human, judge, lambda r: statistic(r, judge_type))
    if judge_type == "mcq":
        result["human_human_pooled"] = krippendorff_alpha(human, level="ordinal")
        result["judge_human_pooled"] = krippendorff_alpha(pairs, level="ordinal")
        result["criteria"] = criterion_diagnostic(human, pairs)
    return result


def gate_diagnostic(human: Ratings, judge: dict, catalog, agent: str) -> dict:
    """Judge-human Fleiss on mcq gates binarized at min_acceptable, per criterion.

    A diagnostic of agreement at the pass/fail cut; not part of the score or
    of trusting the judge. Drift channels are skipped, since their binarized
    form is constant.
    """
    results = {}
    for question in catalog.mcq:
        criterion = question_id(agent, question.id)
        options = [option.id for option in question.options]
        if criterion in results or question.min_acceptable == options[0]:
            continue

        def passes(rung: int) -> bool:
            return binarize_gate(options[rung], options, question.min_acceptable)

        units = [unit for unit in human if unit[1] == criterion]
        binarized = {u: {rater: passes(rung) for rater, rung in human[u].items()} for u in units}
        pairs, _ = judge_vs_consensus(binarized, {u: passes(judge[u]) for u in units if u in judge})
        results[criterion] = {
            "n_units": len(pairs),
            "kappa": fleiss_kappa(pairs) if pairs else float("nan"),
            "pct": percent_agreement(pairs),
        }
    return results


def print_loo(loo: dict[str, dict]) -> None:
    """Leave-one-out summary: the fair judge-vs-annotator comparison (diagnostic)."""
    scored = [d for d in loo.values() if not (math.isnan(d["annotator"]) or math.isnan(d["judge"]))]
    if not scored:
        print("  leave-one-out: no annotator has a usable reference")
        return
    mean = lambda key: sum(d[key] for d in scored) / len(scored)
    beats = sum(d["judge"] >= d["annotator"] for d in scored)
    detail = "  ".join(f"{a} {d['annotator']:.2f}/{d['judge']:.2f} (n={d['n_units']})" for a, d in loo.items())
    print(f"  leave-one-out (not scored)              annotator {mean('annotator'):6.3f}  judge {mean('judge'):6.3f}  "
          f"judge >= annotator {beats}/{len(scored)}")
    print(f"    annotator/judge: {detail}")


def setting_score(results: dict[tuple[str, str], dict]) -> float:
    """Unweighted mean of judge_human over the 6 (agent, judge_type) results."""
    return sum(r["judge_human"] for r in results.values()) / len(results)


def choose_setting(scores: dict[str, float]) -> str:
    """The winning thinking setting; `low` also wins within TIE_MARGIN.

    Raises on a NaN score: the rule says nothing about an undefined judge, and
    every comparison with NaN is False, which would hand the win to `low`.
    """
    if any(math.isnan(score) for score in scores.values()):
        raise ValueError(f"a setting has an undefined score: {scores}")
    if abs(scores["default"] - scores["low"]) < TIE_MARGIN:
        return "low"
    return max(scores, key=scores.get)


def verdict_path(short: str, setting: str, split: str, tag: str | None = None) -> Path:
    suffix = "_validation" if split == "validation" else ""
    if tag:
        suffix += f"_{tag}"
    return JUDGE_DIR / f"calib_{short}_judge_{setting}{suffix}.jsonl"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=SPLITS, default="calibration")
    parser.add_argument("--settings", nargs="+", choices=SETTINGS, default=list(SETTINGS),
                        help="judge outputs to score (default: both)")
    parser.add_argument("--agents", nargs="+", choices=list(AGENTS), default=list(AGENTS),
                        help="agents to score (default: all in AGENTS)")
    parser.add_argument("--judge-types", nargs="+", choices=JUDGE_TYPES, default=list(JUDGE_TYPES),
                        help="judge types to score (default: both); an adjustment round may hold one only")
    parser.add_argument("--tag", default=None,
                        help="read calib_<agent>_judge_<setting>_<tag>.jsonl, the verdicts of a "
                             "judge-prompt adjustment round (e.g. adj2)")
    parser.add_argument("--labels", type=Path, default=EXPORT_DIR,
                        help=f"folder holding <agent>/annotations.jsonl and key.jsonl (default {EXPORT_DIR})")
    args = parser.parse_args()
    if args.split == "validation" and len(args.settings) != 1:
        parser.error("the validation half is read by the winning setting only: pass one --settings")
    # the setting choice is defined over all 6 judges, on the unadjusted verdicts
    decides = (args.split == "calibration" and args.tag is None
               and len(args.agents) * len(args.judge_types) == 6)

    scores = {}
    for setting in args.settings:
        print(f"== {setting} ({args.split}{', ' + args.tag if args.tag else ''})")
        results = {}
        for agent in args.agents:
            catalog = load_judge_catalog(agent)
            rows = load_jsonl(args.labels / agent / "annotations.jsonl")
            rows = in_split(rows, load_key(agent, args.labels), args.split)
            path = verdict_path(AGENTS[agent], setting, args.split, args.tag)
            for judge_type in args.judge_types:
                human = human_ratings(rows, judge_type, catalog)
                judge = judge_labels(path, judge_type, agent)
                r = results[(agent, judge_type)] = judge_agreement(human, judge, judge_type)
                print(f"{agent:<22} {judge_type:<10} "
                      f"units {r['n_units']:>4} dropped {r['n_dropped']:>4} no-consensus {r['n_no_consensus']:>3}  "
                      f"human-human {r['human_human']:6.3f} ({r['human_human_pct']:.1%})  "
                      f"judge-human {r['judge_human']:6.3f} ({r['judge_human_pct']:.1%})")
                print_loo(r["loo"])
                if judge_type == "mcq":
                    print(f"  pooled alpha (not scored)               "
                          f"human-human {r['human_human_pooled']:6.3f}  judge-human {r['judge_human_pooled']:6.3f}")
                    for criterion, d in r["criteria"].items():
                        print(f"  criterion {criterion:<30} units {d['n_units']:>4}  "
                              f"alpha h-h {d['human_human']:6.3f} j-h {d['judge_human']:6.3f}  "
                              f"exact {d['exact']:6.1%}  ±1 {d['within_one']:6.1%}  "
                              f"judge-consensus {d['offsets']}")
                    for criterion, d in gate_diagnostic(human, judge, catalog, agent).items():
                        print(f"  gate diagnostic {criterion:<24} "
                              f"units {d['n_units']:>4}  kappa {d['kappa']:6.3f} ({d['pct']:.1%})")
        scores[setting] = setting_score(results)
        print(f"score: {scores[setting]:.3f}\n")

    if len(scores) == 2:
        note = "" if decides else "  (diagnostic only: not the full calibration run)"
        print(f"chosen setting: {choose_setting(scores)}{note}")


if __name__ == "__main__":
    main()
