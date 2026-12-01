"""Pairwise check of one prompt version against baseline, over a frozen run set.

Exploratory and post-hoc: the pairwise judge has no human calibration. A question
(`agents/<agent>/pairwise.yaml`) fixes everything before any verdict exists - the
wording, how a response is shown, which cases qualify - and this module turns
it into pairs, runs them and counts the outcomes. No test is run on the counts.

Three kinds of pair, all within one anchor model (anchors are never pooled):

- main: baseline run i vs version run i, for every run of every eligible case.
  Runs are paired by run number rather than crossed: run_number is just an
  index into repeated draws, and crossing would triple the cost for pairs that
  are not independent.
- null: two runs of the same baseline cell. Shows the judge's answer pattern
  when there is no version difference to find.
- padding (only if the question sets `padding`): a baseline response vs the
  same response plus a step-by-step restatement of its code (more text, no new
  information). The padded side's win rate measures length bias directly.

Side "a" is always baseline (or the unpadded copy); side "b" is the version
(or the padded copy).
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_pairwise_questions
from metrics.pairwise_forms import FORMS
from models import PairwiseQuestion

# Control runs, fixed with the question. Null uses two baseline runs of one cell;
# padding uses the third, so no baseline response appears in both controls.
NULL_RUNS = (1, 2)
PADDING_RUN = 3

KINDS = ("main", "null", "padding")


def index_questions(questions: list[PairwiseQuestion]) -> dict[str, PairwiseQuestion]:
    """Questions by id, with every form resolvable and no id declared twice."""
    out: dict[str, PairwiseQuestion] = {}
    for question in questions:
        if question.form not in FORMS:
            raise ValueError(f"{question.id}: unknown form {question.form!r}; "
                             f"known: {', '.join(sorted(FORMS))}")
        if question.padding and FORMS[question.form].padding_source is None:
            raise ValueError(f"{question.id}: padding is on, but form {question.form!r} "
                             "has no padding source")
        if question.id in out:
            raise ValueError(f"pairwise question {question.id!r} declared twice "
                             f"({out[question.id].agent}, {question.agent})")
        out[question.id] = question
    return out


def load_questions() -> dict[str, PairwiseQuestion]:
    """Every agent's pairwise questions, by id."""
    agents = sorted(p.parent.name for p in (ROOT / "agents").glob("*/pairwise.yaml"))
    return index_questions([q for agent in agents for q in load_pairwise_questions(agent)])


def _cells(records: list[dict]) -> dict[tuple[str, str, str], dict[int, dict]]:
    """(model, prompt, case_id) -> {run_number: record}."""
    out: dict[tuple[str, str, str], dict[int, dict]] = defaultdict(dict)
    for record in records:
        out[(record["model"], record["prompt"], record["case_id"])][record["run_number"]] = record
    return dict(out)


def eligible_cases(
    records: list[dict], question: PairwiseQuestion, version: str
) -> dict[str, list[str]]:
    """Per anchor model, the cases where every baseline and version run qualifies.

    Cell-level, not run-level: dropping single runs would let a version's
    failure to produce code shrink its own comparison set.
    """
    cells = _cells(records)
    anchors = sorted(
        {m for (m, p, _) in cells if p == question.baseline_prompt}
        & {m for (m, p, _) in cells if p == version}
    )
    out = {}
    for model in anchors:
        cases = sorted({c for (m, p, c) in cells if m == model and p == version})
        keep = []
        for case_id in cases:
            if case_id in question.exclude_cases:
                continue
            base = cells.get((model, question.baseline_prompt, case_id), {})
            ver = cells.get((model, version, case_id), {})
            if base and ver and set(base) == set(ver) and all(
                FORMS[question.form].eligible(r) for r in (*base.values(), *ver.values())
            ):
                keep.append(case_id)
        out[model] = keep
    return out


def padding_targets(
    records: list[dict], question: PairwiseQuestion, version: str
) -> list[dict]:
    """The baseline records whose code needs a paraphrase for the padding control."""
    if not question.padding:
        return []
    cells = _cells(records)
    return [
        cells[(model, question.baseline_prompt, case_id)][PADDING_RUN]
        for model, cases in eligible_cases(records, question, version).items()
        for case_id in cases
        if PADDING_RUN in cells[(model, question.baseline_prompt, case_id)]
    ]


def padding_key(record: dict) -> tuple[str, str, int]:
    return (record["model"], record["case_id"], record["run_number"])


def _clean(question: PairwiseQuestion, record: dict) -> bool:
    checks = record.get("checks") or {}
    return all(checks.get(name) is True for name in question.clean_checks)


def _side(question: PairwiseQuestion, record: dict, extra: str | None = None) -> tuple[str, str]:
    """(text shown to the judge, normalized explanation) for one side."""
    text = FORMS[question.form].normalize(record)
    if extra:
        text = f"{text} {extra}".strip()
    return FORMS[question.form].render(record, text), text


def build_pairs(
    records: list[dict],
    question: PairwiseQuestion,
    version: str,
    cases_by_id: dict,
    padding: dict[tuple[str, str, int], str],
) -> list[dict]:
    """Every comparison of the question for one version, main pairs first.

    A padding pair whose paraphrase is missing from `padding` is skipped; the
    caller decides whether that is an error.
    """
    cells = _cells(records)
    pairs = []

    def add(kind, model, case_id, rec_a, rec_b, extra_b=None):
        shown_a, text_a = _side(question, rec_a)
        shown_b, text_b = _side(question, rec_b, extra_b)
        pairs.append({
            "kind": kind,
            "question": question.id,
            "version": version,
            "model": model,
            "case_id": case_id,
            "prompt_a": rec_a["prompt"],
            "prompt_b": rec_b["prompt"],
            "run_a": rec_a["run_number"],
            "run_b": rec_b["run_number"],
            "words_a": len(text_a.split()),
            "words_b": len(text_b.split()),
            **({"clean": _clean(question, rec_a) and _clean(question, rec_b)}
               if question.clean_checks else {}),
            "_context": FORMS[question.form].context(cases_by_id[case_id]),
            "_shown_a": shown_a,
            "_shown_b": shown_b,
        })

    eligible = eligible_cases(records, question, version)
    for model, cases in eligible.items():
        for case_id in cases:
            base = cells[(model, question.baseline_prompt, case_id)]
            ver = cells[(model, version, case_id)]
            for run in sorted(base):
                add("main", model, case_id, base[run], ver[run])
    for model, cases in eligible.items():
        for case_id in cases:
            base = cells[(model, question.baseline_prompt, case_id)]
            if all(r in base for r in NULL_RUNS):
                add("null", model, case_id, base[NULL_RUNS[0]], base[NULL_RUNS[1]])
    if not question.padding:
        return pairs
    for model, cases in eligible.items():
        for case_id in cases:
            record = cells[(model, question.baseline_prompt, case_id)].get(PADDING_RUN)
            if record is None or padding_key(record) not in padding:
                continue
            add("padding", model, case_id, record, record, padding[padding_key(record)])
    return pairs


def pair_key(row: dict) -> tuple:
    return (row["kind"], row["version"], row["model"], row["case_id"], row["run_a"], row["run_b"])


def length_matched(row: dict, max_diff: float) -> bool:
    """Whether the two explanations differ by less than `max_diff` of the longer one."""
    longer = max(row["words_a"], row["words_b"])
    return longer > 0 and abs(row["words_a"] - row["words_b"]) / longer < max_diff


def _tally(rows: list[dict]) -> dict:
    counts = {k: 0 for k in ("a", "b", "both", "neither", "inconsistent", "failed")}
    for row in rows:
        counts[row["outcome"]] += 1
    n = len(rows)
    consistent = n - counts["inconsistent"] - counts["failed"]
    return {
        "pairs": n,
        "b_wins": counts["b"],
        "a_wins": counts["a"],
        "both": counts["both"],
        "neither": counts["neither"],
        "inconsistent": counts["inconsistent"],
        "failed": counts["failed"],
        "consistent": consistent,
        # wins minus losses over ALL pairs: inconsistent and failed count as ties
        "net_b": (counts["b"] - counts["a"]) / n if n else None,
        "b_win_share_of_consistent": counts["b"] / consistent if consistent else None,
    }


def summarize(rows: list[dict], question: PairwiseQuestion) -> dict:
    """Counts per (version, anchor, kind), plus the question's reading rule applied.

    Side "b" is the version in main pairs, the second run in null pairs and the
    padded copy in padding pairs, so `net_b` reads the same way in all three.
    """
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["version"], row["model"], row["kind"])].append(row)

    out: dict = {}
    for (version, model, kind), group in sorted(groups.items()):
        entry = _tally(group)
        if kind == "padding":
            share = entry["b_win_share_of_consistent"]
            entry["length_bias_threshold"] = question.length_bias_threshold
            entry["length_biased"] = share is not None and share > question.length_bias_threshold
        if kind == "main":
            matched = [r for r in group if length_matched(r, question.length_match_max_diff)]
            entry["length_matched"] = _tally(matched)
            if question.clean_checks:
                entry["clean"] = _tally([r for r in group if r["clean"]])
            per_case: dict[str, int] = defaultdict(int)
            for row in group:
                per_case[row["case_id"]] += (row["outcome"] == "b") - (row["outcome"] == "a")
            entry["per_case_net"] = dict(sorted(per_case.items()))
        out.setdefault(version, {}).setdefault(model, {})[kind] = entry

    # The rule is applied to the padding pairs of both anchors pooled: length bias
    # is a property of the judge, which is the same for both. Per-anchor shares
    # stay above as descriptive numbers.
    for version in out:
        padding = [r for r in rows if r["version"] == version and r["kind"] == "padding"]
        if not padding:
            continue
        pooled = _tally(padding)
        share = pooled["b_win_share_of_consistent"]
        pooled["length_bias_threshold"] = question.length_bias_threshold
        pooled["length_biased"] = share is not None and share > question.length_bias_threshold
        out[version]["padding_pooled"] = pooled
        out[version]["main_interpretable"] = not pooled["length_biased"]
    return out
