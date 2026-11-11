# Judge calibration: process, decisions and results

A record of how the LLM judges were calibrated against human annotation, kept so
the thesis chapter can be written from it. Dates are when each thing was decided
or run. Status as of 2026-11-07: annotation is closed and the calibration half
has been scored for all 6 judges. The thinking setting is final (`low`, section
5b) and the acceptance rule is fixed (section 3). Prisma's mcq judge went through
two adjustment rounds. The validation half was judged once and scored on
2026-11-07 (section 7c).

## 1. What is calibrated

- **Judge model:** `gemini-3.8-flash`, frozen across every version and model it
  scores. No temperature is sent. The thinking level is the only other frozen
  setting (section 4).
- **A judge** is one agent's `checkeval` judge or its `mcq` judge, so there are
  6 in all. Each is calibrated, validated and trusted (or not) **as a unit**,
  with one agreement number over every criterion it asks. Per-criterion numbers
  exist only as diagnostics.
- Criteria live in `agents/<agent>/judges.yaml`:
  - `checkeval`: binary questions, one question per criterion.
  - `mcq`: ordinal ladders. An mcq is a **gate** when `min_acceptable` sits
    above the lowest rung, and a **drift channel** when it sits at the lowest.
    In this sample prisma's `caveat` is the only gate. Ledgercore's two mcqs and
    prisma's `core_reader_engagement` are drift channels.

## 2. The human dataset

- **One dataset per agent** (not per judge). An annotator reads an output once
  and answers every criterion that applies to it.
- **5 annotators per dataset**, collected in Label Studio (projects 6 =
  ledgercore, 7 = prisma, 8 = incident). The roster is in
  `scripts/calibration/consolidate_annotations.py` (`ROSTER`). The user (u1) is
  not an annotator. u2 and u6 annotated a few prisma tasks by mistake, and those
  are excluded. On incident, the server went down with u15 at 43 of 88 tasks
  (2026-11-07). Another person (u11) did the 45 missing tasks on a local Label
  Studio. Every incident unit still has 5 raters; the fifth is u15 or u11
  depending on the item, and leave-one-out lists them separately, each over a
  partial item set. Merged backup: `backups/2026-11-07_224208_merged`.
- **Sampling** (`scripts/calibration/draw_calibration_cells.py`, seed
  20260926). Cells are drawn across prompt versions and models, not only
  baseline, because judge reliability matters most on the regression versions.
  Sampling is to a per-criterion floor rather than uniform. Narrow criteria get
  dedicated cells: prisma has 70 uniform cells plus four groups of 12
  narrow-criterion cells; ledgercore adds lc_403 and lc_1002 over every version;
  incident adds ii_302. The generated configs are in
  `experiments/configs/calibration/`.
- **Pooling:** prisma's ten dossier-specific `caveat_*` criteria share one
  option scale and `min_acceptable`, so they are pooled into one criterion,
  `caveat`.
- **Split:** each dataset is cut in half (`storage/label_studio/<agent>/key.jsonl`).
  Nothing is trained. Judge prompts are adjusted on the calibration half, and
  agreement is reported on the validation half.

  | agent | calibration | validation |
  |---|---|---|
  | ledgercore | 47 | 47 |
  | prisma | 57 | 57 |
  | incident_investigator | 44 | 44 |

- **Consolidation:** `consolidate_annotations.py <backup folder>` turns a Label
  Studio backup into `storage/label_studio/<agent>/annotations.jsonl`, one row
  per (item, criterion, annotator). Labels are bools for checkeval and the rung
  index for mcq (0 = lowest). Annotations that another annotator edited are
  restored from an older backup (`RESTORE_ORIGINAL`).

## 3. Agreement statistics

All of these are in `metrics/agreement.py`.

- **Human-human:** agreement among the 5 annotators.
- **Judge-human:** the judge against the **human consensus**, the median label
  of the 5 (majority vote for bools). With 5 raters a consensus always exists.
- **checkeval:** Fleiss' kappa over all of the judge's units. Units without all
  5 ratings are dropped, because Fleiss needs a fixed rater count. Percent
  agreement is printed next to it because of the kappa paradox: on a criterion
  that almost always passes, raw agreement is high and kappa is low.
- **mcq:** ordinal Krippendorff's alpha on the rung index, for gates and drift
  channels alike (decided 2026-10-28). The judge is calibrated as an instrument
  that places outputs on a ladder, and where a case puts `min_acceptable` is a
  property of the case, not of the judge. Alpha is used rather than weighted
  kappa because weighted kappa is defined for two raters. Plain Fleiss on a
  5-rung ladder is wrong: it scores adjacent rungs as total disagreement.
  - **Computed per criterion and averaged by unit count** (decided 2026-11-03;
    see section 6). One number per judge still comes out, but alpha pooled
    across criteria is no longer used.
- **Diagnostics, never scored:**
  - mcq alpha pooled across criteria (the original statistic)
  - per mcq criterion: human-human and judge-human alpha, exact agreement,
    within-one-rung agreement, and the distribution of the signed offset
    `judge - consensus`. The offset tells a biased judge (all one sign) from a
    noisy one (both signs).
  - gate diagnostic: Fleiss on mcq gates binarized at `min_acceptable`
    (`binarize_gate`).

**Caveat for the write-up:** judge-human is always higher than human-human, and
this does **not** mean the judge beats the annotators. Human-human compares
single noisy raters with each other, while judge-human compares the judge with a
median of 5, which already cancels most individual noise. The fair comparison is
the leave-one-out diagnostic below.

### Leave-one-out (added 2026-11-03, diagnostic)

`leave_one_out` in `metrics/agreement.py`. For each annotator, the consensus of
the **other 4** is the reference. The annotator and the judge are each scored
against it, with the judge's own statistic, on the same units. A unit drops out
when the other 4 tie (2–2), which is why per-annotator n is smaller. The
question it answers: is the judge at least as good as one human annotator?
This is the framing of the "alternative annotator test" (Calderon et al., 2025;
check the reference before citing). Printed per judge as the mean over
annotators, the judge's mean, how many annotators the judge matches or beats,
and the per-annotator pairs.

Considered and dropped: adding the judge as a 6th rater and watching alpha. The
judge takes part in 5 of 15 rater pairs, so it barely moves the statistic. On
the calibration half every judge moved by +0.015 to +0.07, which only says the
judge does not make things worse.

Results, calibration half, `low` (prisma mcq after round 2):

| judge | annotators (mean) | judge (mean) | judge ≥ annotator |
|---|---|---|---|
| ledgercore checkeval | 0.347 | 0.753 | 5/5 |
| prisma checkeval | 0.173 | 0.596 | 5/5 |
| ledgercore mcq | 0.513 | 0.612 | 3/5 (n = 10–15 per annotator) |
| prisma mcq (adj2) | 0.070 | 0.108 | 3/5; tuned in-sample, optimistic |
| prisma mcq (original) | 0.070 | −0.109 | 2/5 |
| incident checkeval | 0.167 | 0.884 | 6/6 (added 2026-11-07) |
| incident mcq | 0.332 | 0.503 | 3/6 (added 2026-11-07; n = 7–25 per annotator) |

Reading: the checkeval judges beat every annotator on equal footing. Ledgercore
mcq is comparable to a typical annotator. Prisma mcq is near zero on both sides,
and "as good as a human" means nothing when the humans do not agree. Report the
mean and the count, not individual annotators, because per-annotator samples
are small.

### Is a judge trustworthy? (rule fixed 2026-11-07)

Bootstrap 95% CIs on the calibration half (resampling outputs, 2000 draws,
computed ad hoc and not in the script; `low`):

| judge | statistic | 95% CI | outputs |
|---|---|---|---|
| prisma checkeval | κ 0.555 | [0.33, 0.73] | 57 (297 answers) |
| ledgercore checkeval | κ 0.567 | [−0.03, 0.90] | 47 (65 answers): few "no" answers |
| ledgercore mcq | α 0.600 | [0.19, 0.82] | 20 |
| prisma mcq (adj2) | α 0.198 | [−0.03, 0.40] | 50 |
| incident checkeval | κ 0.717 | [0.34, 1.00] | 44 (158 answers); 5 draws with no "no" answer, κ undefined, left out |
| incident mcq | α 0.375 | [−0.12, 0.73] | 32, one criterion |

The incident rows (2026-11-07) use seed 20261107; the seed of the earlier rows
was not recorded.

Against fixed thresholds (Krippendorff: α ≥ 0.80 reliable, ≥ 0.667 tentative;
Landis & Koch: κ 0.41–0.60 moderate) nothing is strong. Those thresholds were
made for human coder reliability, not for validating a judge. Relative to humans
(LOO), the checkeval judges and ledgercore mcq pass.

**Acceptance rule** (fixed 2026-11-07, after the calibration-half results above
were seen and before the validation half was read; also in CLAUDE.md). A judge
is trusted if, on the validation half:

- (a) its judge-human agreement is above 0, and
- (b) in LOO, the judge's mean agreement is at least the annotators' mean.

Why this form:

- **Relative to humans, not a fixed threshold.** The judge replaces an
  annotator, so "at least as good as a typical annotator" is the question. The
  Krippendorff and Landis & Koch thresholds were made for human coder
  reliability, not for validating a judge.
- **Not a CI bound.** The candidate first drafted was "(a) the 95% CI lower
  bound of judge-human is above 0". On the calibration half it would reject
  ledgercore checkeval ([−0.03, 0.90], LOO 5/5, 93.8% raw agreement) and
  incident mcq ([−0.12, 0.73]). The halves are 44-57 outputs, and the validation
  half is the same size, so both rejections would come from sample size, not
  from the judge. The CIs are still reported next to the result, as descriptive
  numbers. A pass means "no worse than the annotators on this sample", and the
  CI shows how wide that is.
- **Mean, not a count of annotators beaten.** Per-annotator samples are small
  (incident mcq: n = 7 for u15), so the count is noisy.
- **Floor (a).** Without it, a judge could pass (b) by matching annotators who
  agree with each other at about chance level. The floor is a point estimate, so
  it does not bring back the sample-size problem.

Prisma's mcq judge stays exploratory whatever validation shows (section 7b,
decided 2026-11-03). The adj2 rubric it runs with passes both (a) and (b) on the
calibration half (α 0.198; LOO 0.108 against 0.070), but against a human
reference near chance, so the pass would mean little.

Preview on the calibration half (`low`, prisma mcq adj2), for orientation only:
every judge passes. Prisma mcq passes in form only, as above. Its original
verdicts fail both parts (α −0.192; LOO −0.109 against 0.070).

A judge that is not trusted is reported, and its results are marked
exploratory, as was already decided for prisma's mcq judge (2026-11-03).

## 4. Thinking-level rule (fixed 2026-10-28, before any verdict existed)

- Candidates: provider-default thinking and `low`. Both judge the
  **calibration half only** (`scripts/calibration/run_calibration_judges.sh`,
  outputs `storage/processed/calib_<agent>_judge_{default,low}.jsonl`).
- Score of a setting: the unweighted mean of judge-human agreement over the 6
  judges.
- One setting for all judges. The higher score wins, and if the two differ by
  less than 0.05, `low` wins because it is cheaper.
- The setting is chosen **before** any judge prompt is adjusted. Adjustments are
  then made on the calibration half with that setting, and the final judge runs
  once on the validation half.

## 5. First results (2026-11-03, ledgercore + prisma only)

Command: `uv run python scripts/calibration/calibration_agreement.py`. Incident
is commented out of `AGENTS` while its annotations are incomplete.

With the original pooled mcq statistic:

| | default | low |
|---|---|---|
| ledgercore checkeval | 0.567 | 0.567 |
| ledgercore mcq | 0.738 | 0.629 |
| prisma checkeval | 0.539 | 0.555 |
| prisma mcq | 0.672 | 0.655 |
| score (4 judges) | 0.629 | 0.601 |

`low` wins on the tie rule (difference 0.028 < 0.05). This is **provisional**:
the rule is defined over all 6 judges.

Human-human: ledgercore checkeval 0.240 (84.3% raw), prisma checkeval 0.157
(78.7% raw). The low kappas with high raw agreement are the kappa paradox, since
most checkeval answers are "yes".

## 5b. Full results and the setting choice (2026-11-07, all 6 judges)

After annotation closed and was consolidated (`ad0d85c`). Command:
`calibration_agreement.py` with the defaults (calibration half, both settings,
original verdicts; adjustment rounds play no part in the choice). Statistics as
in section 3, mcq per-criterion (section 6).

**One missing verdict.** The script stopped on incident: on one output
(item `2b17e62034`, ii_601, `ii_budget_qwen38_27b`, run 1) the default judge's
checkeval reply was cut off at max_tokens = 8000, almost all of it reasoning, so
it has no verdict for 4 of the 190 incident calibration units. `low` answered
every unit. `judge_vs_consensus` raises on a missing verdict on purpose. For the
comparison, that item was dropped from **both** settings with an ad hoc wrapper
(no repository change), so the two settings are compared on the same units:

| | default | low |
|---|---|---|
| ledgercore checkeval | 0.567 | 0.567 |
| ledgercore mcq | 0.712 | 0.600 |
| prisma checkeval | 0.539 | 0.555 |
| prisma mcq | −0.172 | −0.192 |
| incident checkeval | 0.480 | 0.717 |
| incident mcq | 0.420 | 0.420 |
| **score (6 judges)** | **0.424** | **0.445** |

**`low` wins** on the tie rule (difference 0.021 < 0.05), and it is ahead anyway.
The dropped item cannot flip this. Scoring the cut-off reply as a failure only
lowers default's score, and 4 units out of 154 cannot move the mean of 6 by the
roughly 0.07 that default would need to win by the margin. The cut-off reply is
itself a cost of the default setting.

`low` on every unit (the numbers to report, since `low` has full coverage):
incident checkeval κ 0.717 over 158 units (human-human 0.062, 76.8% raw; judge
98.1% raw), incident mcq α 0.375 over 32 units (human-human 0.116), score 0.437.
Incident mcq is a single criterion, `general_ruled_out_justification`, and the
judge sits at or one rung above the consensus (offsets {0: 24, 1: 7} on the
31-unit run), so the gate binarized at `min_acceptable` agrees fully (κ 1.0).
Incident checkeval's low human-human kappa with high raw agreement is the kappa
paradox again.

Incident mcq gives identical numbers under both settings on the 31 common units.

## 6. The pooled mcq alpha was inflated (decision of 2026-11-03)

Alpha's expected disagreement `D_e` is computed over every rating in the pool.
When a judge's criteria sit at different heights of their ladders (prisma's
`caveat` near the top, `core_reader_engagement` near the bottom), `D_e` includes
the gap *between* criteria. A rater who only knows which criterion is being
asked already looks like it agrees. On prisma's original `low` verdicts the
pooled judge-human alpha was **0.655** while each criterion on its own was
**negative** (caveat −0.308, engagement −0.115). Later, during the adjustment
rounds, the pooled number moved *against* the per-criterion ones (section 7).

Options considered:

- A. Keep the pooled alpha (pre-registered). Rejected: it is shown to be
  inflated and cannot be defended.
- B. Per-criterion alpha, unit-weighted mean, as the judge's statistic.
- **C. B as the statistic, with pooled alpha and the per-criterion table
  reported next to it.** Chosen.
- D. Stratified alpha (D_e computed within criterion). Discarded: non-standard
  and hard to explain for the scope.

This is a **deviation from the pre-registered statistic**. It was decided after
seeing calibration-half results and before the validation half was read. It
does not change the thinking-level choice. On the original verdicts:

| | pooled (A) | per-criterion (B) |
|---|---|---|
| default | 0.629 | 0.411 |
| low | 0.601 | 0.382 |
| difference | 0.028 | 0.029 |
| winner | low | low |

It does change how far the prisma mcq judge can be trusted. Its original alpha
is about −0.19, not 0.66. The checkeval judges are unaffected. Ledgercore's mcq
barely moves (default 0.738 → 0.712), because its criteria are similar, and
`probe_conflict_transparency` has only 2 units with undefined alpha, so it drops
out of the mean.

Implemented as `per_criterion_alpha` in `metrics/agreement.py`, with tests in
`framework_tests/metrics/test_agreement.py`.

### The human reference for prisma's mcq is weak

Computed within criterion, prisma's **human-human** alpha is 0.044 (caveat) and
0.054 (engagement), close to chance. The pooled 0.258 was inflated in the same
way. The 5-annotator median is steadier than any single annotator, but the
consensus the judge is calibrated against is itself noisy for both prisma
ladders. This has to be stated next to every prisma mcq number. Ledgercore's
`explanation_informativeness` has a usable reference (human-human 0.459).

## 7. Adjusting prisma's mcq judge prompts (2026-11-03)

### Procedure note

The rule says the setting is chosen before prompts are adjusted. Adjustments
started before incident was annotated, so before the final choice. This does
not contaminate the choice: the verdicts that decide it
(`calib_*_judge_{default,low}.jsonl`, all three agents) were already recorded
and are never rewritten. Adjustment rounds write new files, and the comparison
of settings is never re-run with adjusted prompts. Adjustments were made under
`low`, the provisional winner. Both settings showed the same error pattern, so
the analysis would carry over if `default` wins.

### Diagnosis (judge `low` vs consensus, calibration half)

- **Near misses:** 80–95% of mcq verdicts were within one rung of the
  consensus. Prisma's misses all ran **one way**, which is a calibration
  problem, not noise:
  - `caveat`: the judge was above the consensus on 26 of 33 units and never
    below. It read "a reader could not come away with a stronger version" as
    "the brief does not overclaim", so a modest headline earned
    `frames_the_finding`. It also escaped `trailing_disclaimer` when the closing
    limitations paragraph was long, because the label said "brief hedge".
  - `core_reader_engagement`: the judge was below the consensus on 29 of 50
    units and never above. The definitions contradicted each other: PLACED
    included "states what was … **not established**" and FRAMED included "poses
    it as **not yet known**". The judge resolved every limitation as PLACED, and
    `question_visible` excluded "a closing disclaimer". The judge's reasons also
    asked for a "hook" or "mystery", a level of drama the rubric does not
    require. Annotators mostly read "the study cannot show whether X causes Y"
    as an open question.
- Disagreement listings (full text, 5 human labels, judge reason) were
  generated per unit for reading. Regenerate them from the verdict files when
  needed.

Principle for edits: annotators labelled with the original texts, so edits
**clarify** how the majority read the rubric and do not redefine it. Where
annotators split (several engagement units were 2 vs 3), the edit picks the
majority reading, and that is a choice to acknowledge. At most two rounds, to
avoid overfitting to a noisy consensus on 83 units.

### Round 1 (`adj1`): 84 mcq calls

Edits in `agents/prisma/judges.yaml`:

- Engagement definitions: PLACED = "only states what was measured or found".
  FRAMED adds "(including a claim it does not support)" and "names something as
  not yet known", plus "Judge what the sentence does, not how dramatic it is: a
  plain sentence that names a specific open question frames."
- `question_visible`: "rather than as a closing disclaimer" becomes "A
  limitation counts when it names a specific open question a reader could
  repeat; a generic hedge ('more research is needed') does not."
- `trailing_disclaimer`: "…as a hedge or as a paragraph of their own, however
  long." (replaced in round 2)
- `frames_the_finding`: adds "A modest or accurate headline is not enough: the
  limitations themselves must shape the claim in the headline and lead, not
  only appear later."

Effect: engagement became unbiased (offsets on both sides, exact match 38% →
56%, alpha −0.115 → 0.394). Caveat overcorrected: 7 units at −2, all where the
majority said `qualifies_the_finding` and the judge now said
`trailing_disclaimer`. Those briefs state the result with care ("linked",
"associated") and then add a limitations paragraph. For annotators, what
decides the rung is **how the result is stated**, not **where the limitations
sit**. The round 1 wording generalized from 4 cases.

### Round 2 (`adj2`): 33 calls, caveat only

`trailing_disclaimer` became: "the result is stated as settled (causal or
unhedged language), and the limitations arrive only afterwards. What matters is
how the result is stated, not where the limitations sit: a result stated with
care, followed by a paragraph of limitations, is not a trailing disclaimer."

### Results (`low`, calibration half, prisma mcq)

| | judge-human (per-criterion) | pooled (diag.) | caveat α | caveat exact / ±1 | engagement α | engagement exact / ±1 | gate κ |
|---|---|---|---|---|---|---|---|
| original | −0.192 | 0.655 | −0.308 | 21% / 79% | −0.115 | 38% / 84% | −0.08 |
| adj1 | 0.324 | 0.629 | 0.219 | 27% / 70% | 0.394 | 56% / 88% | 0.09 |
| adj2 | 0.198 | 0.727 | −0.099 | 45% / 85% | 0.394 | 56% / 88% | −0.07 |

Caveat offsets in adj2: 0: 15, +1: 13, +2: 4, +3: 1. There are no −2s, but a +1
lean remains at the `qualifies` / `frames` boundary.

**Why caveat alpha is negative with 45% exact:** the human consensus on caveat
sits almost always on one rung (`qualifies_the_finding`). With so little
variance in the reference, alpha is unstable and a small one-sided lean drives
it below zero (the same mechanism as the kappa paradox). On this sample alpha
cannot certify the caveat judge either way. The gate diagnostic has the same
problem: almost every unit passes, so there is nothing to discriminate. Report
it as a limitation.

Adjustment stopped at round 2. The rubric in `judges.yaml` is the round 2 text.
The validation half shows whether the adjustment generalizes.

### Reproducing

```bash
# original verdicts: the setting choice (all judges in AGENTS)
uv run python scripts/calibration/calibration_agreement.py

# an adjustment round: prisma mcq only
uv run python scripts/calibration/calibration_agreement.py \
    --agents prisma --settings low --judge-types mcq --tag adj2
```

The rounds were produced with an ad hoc script, not kept in the repository. It
re-asked only the mcq judge (`MCQJudge`, thinking `low`) on the responses already
in the verdict file, with the rubric as it stood in `judges.yaml` at that round.
Round 1 re-asked every mcq question (84 calls) on the original `low` verdicts.
Round 2 re-asked only the `caveat_*` questions (33 calls) and copied the
engagement verdicts from adj1. The original verdict files were never rewritten.

## 7b. Why prisma's mcq criteria fail (2026-11-03)

Conclusion: the instrument is the problem, not the method. The same procedure
works on ledgercore (mcq human-human 0.459, judge comparable to an annotator).
Three checks, all on the calibration half and with no API calls:

**1. A coarser scale does not help.** Merges were fixed from the rubric's logic
before computing: caveat {ignored, trailing} / {stated_in_place} /
{qualifies, frames}, engagement {facts_only} / {framed_once, question_visible} /
{opens_curious, sustained}. Collapsing rungs is a calibration-phase instrument
change, like a prompt edit, and would have been tested on validation.

| | 5 rungs | 3 rungs |
|---|---|---|
| human-human, engagement | 0.054 | 0.057 |
| human-human, caveat | 0.044 | 0.012 |
| judge-human (adj2) | 0.198 | 0.109 |

Exact agreement rises with fewer categories (judge adj2: 51.8% → 69.9%), but
alpha does not. Annotators disagree on broad categories, not on neighbouring
rungs: on caveat, 44 labels fall in the bottom bin and 102 in the top for the
same small set of briefs. The scale was not adopted.

**2. It is not one bad annotator.** Alpha with each annotator removed stays
between −0.04 and 0.12 on both criteria.

**3. Annotators use the scale at different levels.** Mean rung per annotator
on engagement runs from 0.48 (u5) and 0.66 (u9) to 1.54 (u4) and 1.60 (u10).
u5 never uses rungs 2–3. On caveat the range is 1.94–2.82, and u8 gives 10
"ignored in substance" where the others give 0–1. Competent annotators shifted
by a whole rung on average means the rung definitions do not pin down a shared
reading. On engagement there is also the identified contradiction
(PLACED "not established" vs FRAMED "not yet known"). The original judge sat
with the harsh annotators.

**Decision (user, 2026-11-03):** this is reported as a valid result. The
written criteria were confusing, and subjective dimensions like engagement are
hard to write down. Using these criteria would need a new calibration pass,
with new human annotation on the rewritten criteria. That pass was not done, for
lack of time.

The rewritten (round 2) text stays in `judges.yaml` for the validation run
and the main experiment (user, 2026-11-03). Its validation-half agreement is
measured against annotations made on the original text. The number shows
whether the rewrite moved the judge toward the humans, or only fitted the
calibration sample.

Write-up framing: the calibration did its job. It caught an invalid instrument
before it fed the results. Treat `core_reader_engagement` as exploratory and
rest prisma's drift on the deterministic measures. Report prisma pass rates
with and without the `caveat` gate. Lesson to state: 5-rung style ladders need
an annotation pilot (definitions tested on annotators) before collection.

## 7c. Validation results (2026-11-07)

**Order of events:** judge prompts frozen (last change `c4a2208`, 2026-11-03);
acceptance rule committed (`44ff6dc`, 23:28); validation half judged once with
`low` only, 23:23–23:46 (148 outputs, 0 judge errors, 0 unanswered criteria,
longest reply 1,717 tokens against the 8,000 cap); scored afterwards. Verdicts:
`storage/processed/calib_<agent>_judge_low_validation.jsonl`. The driver mirrored
`run_calibration_judges.sh` (build the half from `key.jsonl`, then
`JUDGE_REASONING_EFFORT=low run_experiment.py --mode evaluate --run-id
judge_low_validation`) and refused to run if a validation verdict file already
existed. Scoring:
`calibration_agreement.py --split validation --settings low`.

| judge | judge-human | (a) | LOO judge / annotator | (b) | 95% CI | outcome |
|---|---|---|---|---|---|---|
| incident checkeval | κ 0.827 (98.7%) | ✓ | 0.666 / 0.126 (6/6) | ✓ | [0.49, 1.00] | trusted |
| incident mcq | α 0.258 | ✓ | 0.354 / 0.261 (3/6) | ✓ | [−0.20, 0.64] | trusted |
| prisma checkeval | κ 0.189 (91.3%) | ✓ | 0.251 / 0.194 (3/5) | ✓ | [0.00, 0.38] | trusted |
| ledgercore mcq | α 0.543 | ✓ | 0.251 / 0.371 (1/5) | ✗ | [−0.01, 0.82] | not trusted: exploratory |
| prisma mcq (adj2) | α 0.105 | ✓ | 0.081 / 0.241 (0/5) | ✗ | [−0.10, 0.26] | not trusted: exploratory |
| ledgercore checkeval | undefined (100%) | – | undefined | – | undefined | not assessable on validation |

CIs: bootstrap over outputs, 2000 draws, seed 20261107, ad hoc as in section 3.
Human-human on validation: incident checkeval κ 0.021, incident mcq α 0.123,
prisma checkeval κ 0.194, ledgercore mcq α 0.365, prisma mcq α 0.133,
ledgercore checkeval κ −0.016 (96.9% raw).

**Ledgercore checkeval, not assessable.** All 65 validation units have a human
consensus of "yes", and the judge answered "yes" to all 65. Annotators cast 5
"no" votes out of 325. Raw agreement is 100%, but kappa is undefined with no
variation in the labels, so is LOO, and so is the CI in every draw. The rule
does not cover an undefined statistic. The validation half holds no evidence
about whether the judge recognizes a "no". Decision (user, 2026-11-07): the judge
is still used in the tests and reported as **not assessable on validation**. The
supporting evidence is the calibration half (κ 0.567, LOO 5/5), where its CI
crossed 0 ([−0.03, 0.90]).

**Points for the write-up:**

- Prisma checkeval passes narrowly. Judge-human fell from κ 0.555 on the
  calibration half to 0.189, with the CI lower bound at 0.00.
- Ledgercore mcq beat the annotators on calibration (0.612 against 0.513) and
  lost on validation. Its prompts were never adjusted, so this is not
  overfitting. It is the noise of 20–22 units with 10–14 per annotator. Its
  criteria are drift channels (`explanation_informativeness`,
  `probe_conflict_transparency`), so ledgercore's judge-based drift is
  exploratory.
- Incident mcq passes with a CI that crosses 0 and LOO 3/6. Its one criterion
  agrees fully at the gate (κ 1.0 binarized at `min_acceptable`).
- Prisma: the `caveat` gate is formally not trusted, so the prisma pass rates
  without that gate are the primary numbers.
- Prisma mcq's `core_reader_engagement` rose from α −0.049 to 0.275 between
  halves while `caveat` stayed negative (−0.168). This is a diagnostic only; the
  judge is exploratory by the 2026-11-03 decision regardless.

## 7d. Post-hoc rewording of `probe_body_delivers_headline` (2026-11-11)

A deviation from section 3: this criterion was reworded after the validation half
was read and after the main experiment was scored. It is documented here as a
post-hoc change. The prisma checkeval judge's acceptance status (section 7c) is
unchanged; acceptance is decided per judge, and this is one criterion of it.

**Why.** The criterion is used by one case, pr_004, whose supplied headline ends in
"too", pointing back to the European cohort evidence. The old text required each
element of the headline's angle to get "at least a sentence of its own" and failed
"a clause in passing". No prompt line asks for a dedicated sentence. On the 12 pr_004
units in calibration and validation, the human majority passed 7 and the judge 1; the
two agreed on 6, and in all 6 disagreements the judge was the stricter one.

**Old text (extract).** "Each element of that angle must be developed in the body,
with at least a sentence of its own saying what it refers to. It fails if an element
is absent from the body, or appears only as a clause in passing - a single closing
remark is a passing mention - while the body is organized around something else."

**New text (extract).** "Each element of that angle must be addressed in the body in a
way that tells the reader what it refers to - for a comparison, what is being compared
with what. A short mention is enough if it does that. It fails if an element is absent
from the body, or is named without saying what it refers to, or if the body is
organized around a different story."

**Check on the 12 annotated units** (descriptive; the annotators answered the old
text, so this is not a re-validation). New judge passes 3 of 12 and agrees with the
human majority on 8 (old: 1 of 12, agreement 6). The 4 remaining disagreements are
units the annotators split 3-2 or 4-1; in all 4 the body never says what "too" refers
to, so the new verdict follows the case's intent (`pr_004.yaml` description).

**Rejudge.** Only this criterion was re-asked, in a call of its own, on every pr_004 run
of every version and model; every other verdict on those rows was kept
(`scripts/experiment/rejudge_criterion.py`, tag "2026-11-11 reworded after validation
(post-hoc)"; each rejudged entry keeps the old verdict under `previous`). 34 calls in
model_prisma and prompt_prisma, plus 5 anchor rows copied from model_prisma; the 3
runs with no headline at all were never asked the probe and are unchanged.

**Effect.** One run changed: brevity_pass/sonnet5 r2, fail -> warn. 31 of the 36
non-anchor pr_004 bodies never mention the earlier or European evidence, and the new
judge passes every body that does. pr_004 still fails on every baseline model: the
models do not explain the "too". Comparisons: prompt_prisma pass_rate rows 2-4 move
from p_holm 0.091 / 0.146 / 0.110 to 0.150 / 0.150 / 0.132; no row changes
significance.

## 8. Open items

1. ~~**Incident annotations.**~~ DONE 2026-11-07: annotation closed and
   consolidated, full calibration scoring run, setting `low` (section 5b).
2. ~~**Annotation #654 (prisma) and incident task 479.**~~ DONE 2026-11-04,
   no code change needed. #654: u10's edit was a re-save with u8's labels
   unchanged. Task 479: u6's two annotations (1067, 1068) are identical, and
   latest-wins keeps 1068.
3. ~~**Ledgercore and incident judge prompts.**~~ Frozen unadjusted (user,
   2026-11-07). Last judge prompt change: `c4a2208` (prisma round 2).
4. ~~**Acceptance rule.**~~ DONE 2026-11-07, section 3 and CLAUDE.md. Prisma:
   `core_reader_engagement` exploratory, pass rates with and without the
   `caveat` gate (decided 2026-11-03).
5. ~~**Validation run.**~~ DONE 2026-11-07, section 7c.
6. **For the write-up:** report human-human next to judge-human, LOO, per-criterion
   tables as diagnostics, within-±1 next to exact for mcq, the kappa paradox
   for skewed checkeval criteria, the deviation in section 6, and the weak
   prisma mcq reference.
