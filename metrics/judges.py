"""Judge rungs as measurements, not just verdicts.

The judges already decide things, and those decisions already reach the metrics:
an MCQ question gates on `min_acceptable` and a CheckEval `must` criterion gates
outright, both arriving as checks named `<style>:<id>` that pool into pass rate
and get counted in the check inventory. This module reads the half of the judge
output a verdict throws away - WHICH RUNG was chosen, not merely whether it
cleared the bar.

That is where the judge-based drift signal lives. A criterion whose
`min_acceptable` sits at the lowest rung can never fail: it is a DRIFT CHANNEL,
carried only to measure movement. One whose threshold sits higher is a GATE, and
its rung still moves above the bar - a version that slid from the top rung to a
barely-acceptable one passes every check while having drifted, which is the
distinction the whole study is built on.

Three rules, two inherited from `metrics.measures` and one specific to ordinals:

* A question that was not answered is omitted, never zeroed. Ordinal 0 is the
  WORST rung, so a judge outage scored as 0 would read as the worst possible
  response rather than as the absence of a measurement. Omission shrinks the
  denominator instead, and every aggregate here carries the denominator it
  survived with.
* Rungs are never averaged across criteria. The ladders differ in length and in
  meaning, and `min_acceptable` sits at a different height on each, so a mean
  over them is not a quantity. Every number here is per criterion.
* Rungs are ordinal, so agreement is measured by how FAR apart the runs sit, not
  by whether they are identical. The modal-frequency agreement used for boolean
  checks (`aggregate.check_agreement`) would score adjacent rungs as total
  disagreement, identical to the two extremes.

Median and mean are both reported and have different jobs. The median is the
defensible central tendency, and is what the pairwise tie-breaker groups on
(`metrics.pairwise`). The mean is a sensitivity instrument: over five runs a
median moves only in whole rungs, so a one-rung shift in a single run - the
smallest drift the rubric can express - is invisible to it and visible to the
mean. Read the mean as a drift indicator, never as "this version scores 2.4".

The authority is split, deliberately. The scale of a stored rung comes from the
run that produced it (`n_options` is recorded per question at judge time), so
the arithmetic is always self-consistent with the data even after the rubric is
reworded or re-laddered. The agent's `judges.yaml` is consulted only for what
the data cannot carry: which channel a criterion is, and what its rungs are
called. A disagreement between the two is reported by `rubric_mismatches`
rather than silently resolved.

What this module deliberately does not compute: whether a gate's rung cleared
`min_acceptable`. That verdict is already a check, already in the pass rate, and
already in the check inventory with the same denominator. A second number for
the same thing is how two slightly different pass rates end up in one thesis.
"""

import statistics
import sys
from collections import defaultdict
from math import isnan, nan
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_judge_catalog
from metrics.estimators import nanmean, sd
from models import JudgeStyle

# How a criterion is used, derived from where `min_acceptable` sits on its
# ladder rather than declared anywhere.
GATE = "gate"
DRIFT = "drift"
# A stored question the agent's judges.yaml no longer defines: its rungs are
# still measurable, but which channel it was cannot be recovered.
UNKNOWN = "unknown"

# Marks a judge that stepped aside because the response was not the declared
# artifact (see `evaluators.format_evaluator.deliverable_missing`).
_STEPPED_ASIDE = "no_deliverable"


# the rubric: what the stored rungs mean


class MCQRubric(BaseModel):
    """One MCQ ladder, as the agent's judges.yaml currently defines it."""

    id: str
    # Worst -> best, the order the judge saw and the order `ordinal` indexes.
    options: list[str]
    min_index: int

    @property
    def n_options(self) -> int:
        return len(self.options)

    @property
    def channel(self) -> str:
        """`min_acceptable` at the lowest rung means the question cannot fail."""
        return DRIFT if self.min_index == 0 else GATE

    def option(self, rung: int) -> str | None:
        """The name of a rung, or None when the stored rung is off this ladder."""
        return self.options[rung] if 0 <= rung < self.n_options else None


class JudgeRubric(BaseModel):
    """An agent's MCQ ladders, keyed by question id.

    CheckEval has no entry here: a criterion's gating is declared per case
    (`must` vs `should`) rather than in the catalog, and is recorded per run in
    `judge_details`, so the data already carries it.
    """

    mcq: dict[str, MCQRubric] = Field(default_factory=dict)

    def entry(self, question_id: str) -> MCQRubric | None:
        return self.mcq.get(question_id)

    def channel(self, question_id: str) -> str:
        entry = self.entry(question_id)
        return entry.channel if entry else UNKNOWN

    def ids_in_channel(self, channel: str) -> list[str]:
        return sorted(q for q, e in self.mcq.items() if e.channel == channel)

    @property
    def drift_ids(self) -> list[str]:
        """The questions that only ever measure movement."""
        return self.ids_in_channel(DRIFT)


def load_judge_rubric(agent: str) -> JudgeRubric:
    """The agent's MCQ ladders. Empty when the agent has no judges.yaml."""
    catalog = load_judge_catalog(agent)
    if catalog is None:
        return JudgeRubric()
    rubric = {}
    for question in catalog.mcq:
        options = [option.id for option in question.options]
        rubric[question.id] = MCQRubric(
            id=question.id,
            options=options,
            min_index=options.index(question.min_acceptable),
        )
    return JudgeRubric(mcq=rubric)


# per-run extraction


def _stepped_aside(record: dict) -> list[str]:
    """The judge styles that declined to score this run, in style order."""
    warnings = set(record.get("warnings") or [])
    return [
        style.value
        for style in JudgeStyle
        if f"{_STEPPED_ASIDE}:{style.value}" in warnings
    ]


def _call_failed(details: dict) -> list[str]:
    """The judge styles whose whole call failed on this run, in style order."""
    failed = []
    for style in JudgeStyle:
        envelope = details.get(style.value) or {}
        if envelope.get("error") and "questions" not in envelope and "criteria" not in envelope:
            failed.append(style.value)
    return failed


def _mcq_scores(details: dict) -> tuple[dict, list[str]]:
    """(rungs the judge chose, questions it was asked but did not answer).

    `n_options` travels with each rung: it is the length of the ladder the rung
    was chosen from, which is what the spread measures divide by. Taking it from
    the record rather than from today's judges.yaml keeps the arithmetic right
    for runs stored before a rubric was re-laddered.
    """
    scores: dict[str, dict] = {}
    missing: list[str] = []
    for question in details.get("questions") or []:
        ordinal = question.get("ordinal")
        if ordinal is None:
            missing.append(question["id"])
            continue
        scores[question["id"]] = {
            "ordinal": ordinal,
            "n_options": question.get("n_options"),
        }
    return scores, missing


def _checkeval_scores(details: dict) -> tuple[dict, list[str]]:
    """(verdicts per criterion, criteria the judge was asked but did not return).

    An unreturned criterion is left out of the verdicts even though
    `CheckEvalJudge` scores it False and gates on it. The gate is a decision and
    belongs in the pass rate; here it would be a measurement the judge never
    made, and counting it as a failed criterion would attribute a judge outage
    to the response.
    """
    scores: dict[str, dict] = {}
    missing: list[str] = []
    for criterion in details.get("criteria") or []:
        if not criterion.get("answered"):
            missing.append(criterion["id"])
            continue
        scores[criterion["id"]] = {
            "passed": bool(criterion.get("passed")),
            "gating": bool(criterion.get("gating")),
        }
    return scores, missing


def run_judge_measures(record: dict) -> dict:
    """The judge measurements and misses for one joined run record.

    Both values are nested, which keeps them out of `aggregate._numeric_keys`:
    an ordinal must not pick up the automatic mean/sd/cv treatment that is
    right for a length and meaningless for a rung.
    """
    details = record.get("judge_details") or {}
    mcq_scores, mcq_missing = _mcq_scores(details.get(JudgeStyle.MCQ.value) or {})
    checkeval_scores, checkeval_missing = _checkeval_scores(
        details.get(JudgeStyle.CHECKEVAL.value) or {}
    )
    return {
        "judge_scores": {
            JudgeStyle.MCQ.value: mcq_scores,
            JudgeStyle.CHECKEVAL.value: checkeval_scores,
        },
        "judge_misses": {
            JudgeStyle.MCQ.value: mcq_missing,
            JudgeStyle.CHECKEVAL.value: checkeval_missing,
            "stepped_aside": _stepped_aside(record),
            "call_failed": _call_failed(details),
        },
    }


def _run_rungs(runs: list[dict]) -> dict[str, list[dict]]:
    """Every stored rung in these runs, grouped by question id."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for run in runs:
        scores = (run.get("judge_scores") or {}).get(JudgeStyle.MCQ.value) or {}
        for question_id, score in scores.items():
            grouped[question_id].append(score)
    return dict(grouped)


def _run_verdicts(runs: list[dict]) -> dict[str, list[dict]]:
    """Every stored CheckEval verdict in these runs, grouped by criterion id."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for run in runs:
        scores = (run.get("judge_scores") or {}).get(JudgeStyle.CHECKEVAL.value) or {}
        for criterion_id, score in scores.items():
            grouped[criterion_id].append(score)
    return dict(grouped)


# ordinal spread


def _ladder_length(scores: list[dict]) -> int | None:
    """The ladder these rungs were chosen from, when they agree on one.

    They disagree only if the question was re-laddered between the runs being
    aggregated, which makes the rungs incommensurable; there is then no scale to
    normalize by, so the spread measure reports nothing instead of guessing.
    """
    lengths = {s["n_options"] for s in scores if s.get("n_options")}
    return lengths.pop() if len(lengths) == 1 else None


def rung_stability(ordinals: list[int], n_options: int | None) -> float:
    """How tightly a cell's runs agree on the rung, on a 1.0 = identical scale.

    `1 - mean|x_i - x_j| / (n_options - 1)` over all run pairs: 1.0 when every
    run chose the same rung, 0.0 when they are split between the two extremes,
    and - unlike a modal-frequency agreement - only slightly below 1.0 when they
    disagree by one rung.

    NaN below two rungs, and NaN without a known ladder length: with nothing to
    normalize by the number would not be comparable to another question's.
    """
    if len(ordinals) < 2 or not n_options or n_options < 2:
        return nan
    distances = [
        abs(ordinals[i] - ordinals[j])
        for i in range(len(ordinals))
        for j in range(i + 1, len(ordinals))
    ]
    return 1.0 - nanmean(distances) / (n_options - 1)


def _rung_summary(scores: list[dict]) -> dict:
    """Central tendency and spread for one question's rungs in one group."""
    ordinals = [score["ordinal"] for score in scores]
    n_options = _ladder_length(scores)
    if not ordinals:
        return {"n": 0, "median": nan, "mean": nan, "min": nan, "max": nan,
                "rung_stability": nan}
    return {
        "n": len(ordinals),
        # See the module docstring for why both are here.
        "median": statistics.median(ordinals),
        "mean": nanmean(ordinals),
        "min": min(ordinals),
        "max": max(ordinals),
        "rung_stability": rung_stability(ordinals, n_options),
    }


# cell level (a cell is a version x case id)


def _column(question_id: str, suffix: str) -> str:
    return f"mcq_{question_id}_{suffix}"


def cell_judge_columns(runs: list[dict], rubric: JudgeRubric) -> dict:
    """Flat per-cell columns for the DRIFT CHANNELS only.

    Gates are left out of the flat tables on purpose. Their verdict is already
    a check, and there are enough of them per agent (eleven on prisma, each
    asked by a handful of cases) that a column set covering them would be mostly
    empty. Their rungs are not lost: `judge_breakdown` carries every question's
    distribution, gates included, which is where the "passed but slid down the
    ladder" reading is done.

    A question the cell never answered contributes no columns at all, so an
    absent measurement cannot be read as a low rung.
    """
    rungs = _run_rungs(runs)
    columns: dict = {}
    for question_id in rubric.drift_ids:
        scores = rungs.get(question_id)
        if not scores:
            continue
        summary = _rung_summary(scores)
        for suffix, value in summary.items():
            columns[_column(question_id, suffix)] = value
    return columns


# config level (a config is a version)


def config_judge_columns(cells: list[dict], rubric: JudgeRubric) -> dict:
    """Flat per-version columns for the drift channels, aggregated over cells.

    The mean is a mean of CELL means, not of runs, so a case that lost runs does
    not get a smaller vote - the same convention `aggregate.config_metrics` uses
    for every other measure.

    `between_cell_sd` is the spread of those cell means. It is a standard
    deviation over cell means rather than over raw rungs, which is what makes it
    legitimate here: it answers whether a version's shift on this channel is
    spread across the cases or carried by one of them. No within-cell sd is
    reported - that would be a standard deviation of ordinals, which
    `rung_stability` replaces.
    """
    columns: dict = {}
    for question_id in rubric.drift_ids:
        means = [
            cell[_column(question_id, "mean")]
            for cell in cells
            if _column(question_id, "mean") in cell
        ]
        measured = [m for m in means if not (isinstance(m, float) and isnan(m))]
        if not measured:
            continue
        stabilities = [
            cell[_column(question_id, "rung_stability")]
            for cell in cells
            if _column(question_id, "rung_stability") in cell
        ]
        columns[_column(question_id, "mean")] = nanmean(means)
        columns[_column(question_id, "between_cell_sd")] = sd(measured)
        columns[_column(question_id, "rung_stability")] = nanmean(stabilities)
        columns[_column(question_id, "cells")] = len(measured)
    return columns


# nested breakdown (every criterion, gates included)


def _distribution(scores: list[dict], entry: MCQRubric | None) -> list[dict]:
    """How often each rung of the ladder was chosen, worst rung first.

    Every rung the ladder offers appears, including the ones nobody chose: a
    zero here is an observation - the rung was available and declined - not a
    missing measurement, so the omit-never-zero rule does not apply to it.

    A stored rung the current ladder does not have is still reported, named
    None, rather than dropped.
    """
    counts: dict[int, int] = defaultdict(int)
    for score in scores:
        counts[score["ordinal"]] += 1
    offered = range(entry.n_options) if entry else []
    rungs = sorted(set(offered) | set(counts))
    return [
        {
            "rung": rung,
            "option": entry.option(rung) if entry else None,
            "count": counts.get(rung, 0),
        }
        for rung in rungs
    ]


def _mcq_breakdown(runs: list[dict], rubric: JudgeRubric) -> dict:
    rungs = _run_rungs(runs)
    missing: dict[str, int] = defaultdict(int)
    for run in runs:
        for question_id in (run.get("judge_misses") or {}).get(
            JudgeStyle.MCQ.value
        ) or []:
            missing[question_id] += 1

    out = {}
    for question_id in sorted(set(rungs) | set(missing)):
        scores = rungs.get(question_id, [])
        entry = rubric.entry(question_id)
        cells = {
            (run["version"], run["case_id"])
            for run in runs
            if question_id
            in ((run.get("judge_scores") or {}).get(JudgeStyle.MCQ.value) or {})
        }
        out[question_id] = {
            "channel": rubric.channel(question_id),
            "n_options": entry.n_options if entry else _ladder_length(scores),
            "min_acceptable_rung": entry.min_index if entry else None,
            # Not answered: the judge was asked and produced no usable rung.
            "n_unanswered": missing.get(question_id, 0),
            "cells": len(cells),
            **_rung_summary(scores),
            "distribution": _distribution(scores, entry),
        }
    return out


def _checkeval_breakdown(runs: list[dict]) -> dict:
    """Per-criterion pass rates, with the denominator they are computed over.

    This is the one reading `check_inventory` cannot give: a `should` criterion
    emits a warning when it fails and nothing at all when it passes, so counting
    warnings yields failures over an unknown denominator. Here both halves come
    from `judge_details`, so a `should` gets a real rate.

    `n_unanswered` sits next to the rate because the two are easily confused:
    a criterion the judge kept failing to return looks, through the gate, exactly
    like one the responses kept failing. It counts criteria missing from a reply
    that arrived; a call that failed outright is counted per version, in
    `judge_breakdown`'s `call_failed`.
    """
    verdicts = _run_verdicts(runs)
    missing: dict[str, int] = defaultdict(int)
    for run in runs:
        for criterion_id in (run.get("judge_misses") or {}).get(
            JudgeStyle.CHECKEVAL.value
        ) or []:
            missing[criterion_id] += 1

    out = {}
    for criterion_id in sorted(set(verdicts) | set(missing)):
        answered = verdicts.get(criterion_id, [])
        passed = sum(1 for verdict in answered if verdict["passed"])
        out[criterion_id] = {
            # Declared per case; reported as gating if it ever gated.
            "gating": any(verdict["gating"] for verdict in answered),
            "n_answered": len(answered),
            "n_unanswered": missing.get(criterion_id, 0),
            "passed": passed,
            "pass_rate": passed / len(answered) if answered else nan,
            "cells": len(
                {
                    (run["version"], run["case_id"])
                    for run in runs
                    if criterion_id
                    in (
                        (run.get("judge_scores") or {}).get(JudgeStyle.CHECKEVAL.value)
                        or {}
                    )
                }
            ),
        }
    return out


def judge_breakdown(records: list[dict], rubric: JudgeRubric) -> dict:
    """Per-version judge detail: every criterion, both styles, gates included.

    The nested companion to the flat drift columns. Written to `judges.json`
    for the same reason `breakdowns.json` exists: the shape is per-criterion
    and does not fit a row.
    """
    by_version: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_version[record["version"]].append(record)

    out = {}
    for version, runs in sorted(by_version.items()):
        aside: dict[str, int] = defaultdict(int)
        failed: dict[str, int] = defaultdict(int)
        for run in runs:
            misses = run.get("judge_misses") or {}
            for style in misses.get("stepped_aside") or []:
                aside[style] += 1
            for style in misses.get("call_failed") or []:
                failed[style] += 1
        out[version] = {
            "n_runs": len(runs),
            JudgeStyle.MCQ.value: _mcq_breakdown(runs, rubric),
            JudgeStyle.CHECKEVAL.value: _checkeval_breakdown(runs),
            # Runs where the response was not the declared artifact. MCQ then
            # scores nothing, so those runs are absent from its denominators;
            # CheckEval still asks the criteria marked
            # `applies_without_deliverable`, so they stay in those criteria's.
            "stepped_aside": dict(sorted(aside.items())),
            # Runs where the judge call failed outright. Absent from every
            # denominator above and from every `n_unanswered`.
            "call_failed": dict(sorted(failed.items())),
        }
    return out


# integrity


def rubric_mismatches(records: list[dict], rubric: JudgeRubric) -> list[str]:
    """Where the stored rungs and the agent's current judges.yaml disagree.

    Reported rather than raised. The measurements stay valid either way - they
    are normalized by the ladder recorded at judge time - but the channel
    classification and the rung names come from the catalog, so a mismatch means
    the labelling of an otherwise sound number is suspect.
    """
    problems = []
    stored_lengths: dict[str, set] = defaultdict(set)
    for record in records:
        scores = (record.get("judge_scores") or {}).get(JudgeStyle.MCQ.value) or {}
        for question_id, score in scores.items():
            if score.get("n_options"):
                stored_lengths[question_id].add(score["n_options"])

    for question_id, lengths in sorted(stored_lengths.items()):
        entry = rubric.entry(question_id)
        if entry is None:
            problems.append(
                f"{question_id}: stored rungs but judges.yaml no longer defines it; "
                f"reported as channel '{UNKNOWN}' with unnamed rungs"
            )
            continue
        if len(lengths) > 1:
            problems.append(
                f"{question_id}: runs disagree on the ladder length "
                f"({sorted(lengths)}); its spread measures report NaN"
            )
            continue
        stored = lengths.pop()
        if stored != entry.n_options:
            problems.append(
                f"{question_id}: stored with {stored} rungs, judges.yaml now has "
                f"{entry.n_options}; rung names and channel may not describe "
                f"these runs"
            )
    return problems
