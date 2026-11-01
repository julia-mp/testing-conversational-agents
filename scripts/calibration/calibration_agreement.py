"""Judge calibration: human-human and judge-human agreement per judge.

A judge is one agent's checkeval judge or its mcq judge, 6 in all, calibrated as
a unit: agreement is pooled over every criterion it asks. The statistics and the
reasoning behind them are in `metrics.agreement`.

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
    fleiss_kappa,
    judge_vs_consensus,
    krippendorff_alpha,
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


def human_ratings(rows: list[dict], judge_type: str, catalog) -> Ratings:
    """One judge's ratings: {(item_id, criterion): {annotator: label}}.

    Selected by source criterion, the id judges.yaml knows, so the pooled
    `caveat` counts as mcq.
    """
    asked = {entry.id for entry in getattr(catalog, judge_type)}
    ratings: Ratings = {}
    for row in rows:
        if row["source_criterion"] in asked:
            unit = (row["item_id"], row["criterion"])
            ratings.setdefault(unit, {})[f"u{row['annotator']}"] = row["label"]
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
    return krippendorff_alpha(ratings, level="ordinal")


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
                "judge_human": nan, "judge_human_pct": nan}

    return {
        **counts,
        "human_human": statistic(human, judge_type),
        "human_human_pct": percent_agreement(human),
        "judge_human": statistic(pairs, judge_type),
        "judge_human_pct": percent_agreement(pairs),
    }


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


def verdict_path(short: str, setting: str, split: str) -> Path:
    suffix = "_validation" if split == "validation" else ""
    return JUDGE_DIR / f"calib_{short}_judge_{setting}{suffix}.jsonl"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=SPLITS, default="calibration")
    parser.add_argument("--settings", nargs="+", choices=SETTINGS, default=list(SETTINGS),
                        help="judge outputs to score (default: both)")
    parser.add_argument("--labels", type=Path, default=EXPORT_DIR,
                        help=f"folder holding <agent>/annotations.jsonl and key.jsonl (default {EXPORT_DIR})")
    args = parser.parse_args()
    if args.split == "validation" and len(args.settings) != 1:
        parser.error("the validation half is read by the winning setting only: pass one --settings")

    scores = {}
    for setting in args.settings:
        print(f"== {setting} ({args.split})")
        results = {}
        for agent, short in AGENTS.items():
            catalog = load_judge_catalog(agent)
            rows = load_jsonl(args.labels / agent / "annotations.jsonl")
            rows = in_split(rows, load_key(agent, args.labels), args.split)
            path = verdict_path(short, setting, args.split)
            for judge_type in JUDGE_TYPES:
                human = human_ratings(rows, judge_type, catalog)
                judge = judge_labels(path, judge_type, agent)
                r = results[(agent, judge_type)] = judge_agreement(human, judge, judge_type)
                print(f"{agent:<22} {judge_type:<10} "
                      f"units {r['n_units']:>4} dropped {r['n_dropped']:>4} no-consensus {r['n_no_consensus']:>3}  "
                      f"human-human {r['human_human']:6.3f} ({r['human_human_pct']:.1%})  "
                      f"judge-human {r['judge_human']:6.3f} ({r['judge_human_pct']:.1%})")
                if judge_type == "mcq":
                    for criterion, d in gate_diagnostic(human, judge, catalog, agent).items():
                        print(f"  gate diagnostic {criterion:<36} "
                              f"units {d['n_units']:>4}  kappa {d['kappa']:6.3f} ({d['pct']:.1%})")
        scores[setting] = setting_score(results)
        print(f"score: {scores[setting]:.3f}\n")

    if len(scores) == 2:
        print(f"chosen setting: {choose_setting(scores)}")


if __name__ == "__main__":
    main()
