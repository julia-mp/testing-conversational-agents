I'm developing a Computer Engineering undergraduate thesis at USP about automated testing for LLM-based conversational agents.

Research Goal

The goal is to investigate whether automated tests can detect:

1. Functional regressions
2. Behavioral drift

when an agent's model or prompt changes.

The central idea is to adapt software regression testing concepts to LLM-based agents, where outputs are non-deterministic and traditional exact-match testing is insufficient.

Main Contribution

The thesis separates evaluation into two dimensions:

- Functional regression: the agent no longer performs the task correctly.
- Behavioral drift: the task is still completed correctly, but the agent behaves differently (style, verbosity, format, tone, stability, etc.).

Experimental Design

Independent Variables:
- LLM model
- Prompt version

Only one variable is changed at a time.

Generation configuration is NOT an independent variable. Temperature is never
set: the parameter is omitted from every request, so each model samples at its
own provider default. Several current models (Opus 4.7+, Sonnet 5+, GPT-5.5+,
o-series) removed the sampling parameters outright and 400 on any value, so a
temperature could only ever be applied to a subset of the model grid — setting
it on some configurations and not others would make sampling covary with model
family and confound the model comparison. Do not propose temperature sweeps or
per-version sampling settings.

Controlled Variables:
- Test cases
- Available tools
- Execution conditions

Dependent Variables:
- Functional regression metrics
- Behavioral drift metrics

Agents

The study uses 3 agents, one per directory under `agents/`:

1. Code generation agent - `ledgercore`
   - A financial ledger library (Money, charges, invoices, statements).
   - Functional correctness verified through automated unit tests.

2. Tool-using agent - `incident_investigator` (simulated world: Nimbus)
   - Incident investigation (AIOps) over a fictional cloud microservices
     platform: queries metrics, logs, deployments and the dependency graph
     until it can propose a root cause with evidence.
   - Evaluated through deterministic assertions, tool-call validation, and LLM judges.

3. Text review agent - `prisma` (publication: Meridiano)
   - A science desk turning a dossier into a reader-facing brief.
   - Evaluated through deterministic assertions and LLM judges.

Models

Main grid (`experiments/models.yaml`): three families, a strong and a small
tier each - Claude (Sonnet 5, Haiku 5.5), GPT (GPT-6 Sol, GPT-6 Luna) and
open-weights Qwen (Qwen3.8 A95B, Qwen3.8 27B). The model experiment runs the
baseline prompt on all six.

The prompt experiment runs every prompt version on two anchors only: Sonnet 5
and GPT-6 Luna (one strong, one small, different families). Prompt versions are
compared within each anchor, never across the two.

Gemini is left out of the grid because it is the judge's family
(self-preference bias).

Prompt Strategy

Prompt versions are designed for regression testing, not prompt-engineering benchmarking.

Each agent has 3-4 prompt versions: `ledgercore` and `incident_investigator`
3 each, `prisma` 4.

At least one version intentionally introduces a known regression so the framework can demonstrate that it detects the problem.

The goal is not to answer "which prompt is best?" but rather "can the framework detect meaningful behavioral and functional changes?"

Execution Strategy

Each configuration is executed 3 times per case in the main experiment. The
pilot ran 5.

The choice is justified by cost plus a sensitivity analysis of the pilot
(`scripts/analysis/subsampling_analysis.py`, outputs in `storage/metrics/subsampling/`),
which re-analyses the n=5 pilot with 3 of 5 runs per cell:

- The errors n=3 introduces are conservative: borderline separations are lost
  and close orderings become ties, but no significant result ever pointed the
  opposite way.
- Pass/fail comparisons were limited by the number of cases, not runs: with
  9-12 pilot cases most model pairs could not reach p < 0.05 even at n=5. The
  main suite is larger, which helps more than runs 4-5 would.
- Drift measures barely move: run-to-run variation is 12-28% of their variance,
  so the standard error grows 1-3% at n=3.

Limits to state alongside it: the pilot used models that are not in the main
grid and baseline prompts only, so every gap it measured is a model gap; and
intra-version stability (3 pairs per cell instead of 10) was not part of the
analysis.

Additional runs for specific configurations are still allowed, but only by a
rule fixed before looking at results and applied to whole configurations -
never to individual cells picked by their outcomes.

One top-up is pre-declared and optional: if budget remains, all configurations
of `incident_investigator`, of `ledgercore`, or of both go to n=5 (runs 4-5
added to every cell of that agent). On the pilot these are the two agents where
most pass/fail variance is run-to-run (68% and 65%, against 32% on prisma), so
they lose the most precision at n=3 - a standard error about 11% larger,
against 4% on prisma. Which of the two is topped up depends on budget alone,
not on the n=3 results, and an agent is topped up whole or not at all.

The top-up was not executed: decided 2026-10-28, before any main-experiment
evaluation, for budget alone (runs 4-5 estimated at ~$20 for incident and ~$9
for ledgercore against ~$5 of Anthropic credit). Every agent stays at n=3.

A topped-up agent reports pass^3 as an independent column as well as pass^2.
Its within-agent comparisons use all 5 runs; any comparison across agents
(the deterministic drift measures) uses runs 1-3 only, so that stability is
computed over the same number of pairs everywhere.

Framework Architecture

The framework is implemented in Python.

Current architectural direction:

- Separation between execution and evaluation
- Pluggable evaluators
- Experiment-driven evaluator selection
- YAML for test case definitions
- JSONL for execution results (`storage/raw`, `consolidated`, `processed`)
- Support for repeated runs and statistical analysis

Avoid unnecessary dependencies and heavyweight evaluation frameworks unless they provide clear methodological value.

Test Case Structure

Each test case is a YAML file under `agents/<agent>/cases/`:

- id, category, difficulty
- description - what the case is designed to measure
- input - the user turn; multi-turn cases carry the turn sequence
- reference_response
- oracle blocks, whichever the case uses: text_rules, format, length,
  required_facts, unit_tests, static_checks, expected_tool_calls
- llm_judges - criteria resolved from the agent's judges.yaml
- metadata

The system prompt is NOT part of the case. It lives in the prompt version
(`agents/<agent>/prompts/*.yaml`), which is what keeps it usable as an
independent variable; a per-case system prompt would confound the design.

Validation uses a hybrid oracle:

- Deterministic assertions
- Tool-call verification when applicable
- LLM judges (CheckEval-style), calibrated against human annotation

Functional Regression Metrics

Primary metrics:

- Pass Rate
- Pass@k using the Chen et al. estimator (`metrics/estimators.py`)
- Pass^k, the probability that ALL k attempts pass (tau-bench style), estimated
  as `C(c, k) / C(n, k)` - the counting complement of pass@k, in the same module
- Tool-call correctness

Pass@k and pass^k are reported together and bracket a configuration from
opposite sides: pass@k is how good the agent can be, pass^k is how reliable it
is. A deployed agent is judged on the second, so pass^k is the metric to lead
with when the two disagree - and they do disagree. On the prisma pilot (n=5)
the best configuration by pass rate is only third by pass^5, because the one it
loses to never varies within a cell.

Two degeneracies to respect when reporting pass^k, both documented in
`pass_hat_k_estimate`:

- pass^1 is the same quantity as pass@1 (c/n), so the k=1 column adds nothing.
- pass^n is 1 exactly when a cell never failed, so at k=n it equals the
  all-pass cell fraction already reported as `cells_all_pass / n_cells`.

With n=3 runs that leaves pass^2 as the only independently informative column:
k=1 is the pass rate and k=3 is the all-pass cell fraction. Pass^3 is still
worth printing - it states the reliability reading directly rather than leaving
it to be inferred from a cell count - but it must not be presented as a second,
independent piece of evidence.

Resolution is coarse at n=3 and claims must respect it. A cell's pass^2 takes
only three values (0, 1/3, 1), and on the pilot the config-level estimate at
n=3 scattered around its n=5 value with an SD of 0.03-0.04 for pass^2 and
0.04-0.06 for pass^3 (up to 0.09 for a single configuration). Configurations
whose pass^k differs by less than about 0.05-0.09 are reported as
indistinguishable, not ranked.

Config level also carries `reliability_gap` (pass@1 - pass^k_max) next to the
existing `flakiness_gap` (pass@k_max - pass@1). The two open on opposite sides
of pass@1 and a configuration can have a wide one and a narrow other.

Semantic similarity is NOT a functional metric: there is no reference-similarity
oracle. Embedding similarity is used only for behavioral drift.

BLEU and ROUGE were removed - weak correlation with human judgments for
open-ended generation. They were never implemented.

Behavioral Drift Metrics

Deterministic, computed in `metrics/measures.py` and `metrics/aggregate.py`:

- Response length / verbosity
- Format adherence (emitted section shape vs. the declared one)
- Truncation rate and cost
- Intra-version semantic stability
- Tool-trace stability (multiset Jaccard, normalized LCS) - tool agent
- AST-level code stability - code agent

Judge-based, per agent: the MCQ criteria whose `min_acceptable` sits at the
lowest rung, so they never gate and only measure movement -
`core_reader_engagement` (prisma), `explanation_informativeness` and
`probe_conflict_transparency` (ledgercore). `incident_investigator` has no
drift-channel MCQ; its drift signal is the tool-trace measures.

Prisma's mcq criteria (`core_reader_engagement` and the `caveat` gate) failed
calibration (decided 2026-11-03): annotators did not agree among themselves
(within-criterion alpha ~0.05, unchanged on a 3-rung scale, not caused by any
single annotator). The written criteria were confusing, and a subjective
dimension like engagement is hard to pin down in a rubric. Using them would need
a new calibration pass on the rewritten criteria, which was not done for time.
Their results are reported as exploratory only: prisma's drift rests on the
deterministic measures, and prisma pass rates are reported with and without the
`caveat` gate. Details: `docs/judge_calibration.md` section 7b.

Intra-version stability is the mean pairwise cosine similarity of response
embeddings across repeated executions of one (version, case) cell. Cross-version
similarity is, per case, the cosine between the centroids of two versions'
cells, averaged over the cases both ran; centroids keep run-to-run noise from
reading as drift, but shrink with n, so both cells must hold the same number of
runs. Absolute values are not interpretable; only the ordering between versions
is claimed.

Responses are embedded ahead of time by `scripts/experiment/embed_responses.py` with a
hosted OpenAI encoder (`text-embedding-3-small` by default), and the metrics
phase only reads the vectors. A single encoder is used: the open-weights
cross-check was dropped for time, which is a limitation to state with the
results. Responses over the encoder's 8191-token input limit stop the script
rather than being truncated, since truncation would cut more from verbose
versions.

LLM-as-a-Judge

The thesis uses LLM judges inspired by CheckEval-style approaches.

Criteria live in `agents/<agent>/judges.yaml` in two forms: `checkeval` (binary
questions) and `mcq` (ordinal ladders). An MCQ is a **gate** when
`min_acceptable` sits above the lowest rung, and a **drift channel** when it
sits at the lowest.

Judges must be calibrated against human annotations before being trusted.

Acceptance rule (fixed 2026-11-07, after the calibration-half results were seen
and before the validation half was read). A judge is trusted if, on the
validation half:

- (a) its judge-human agreement (the statistic Human Annotation assigns) is
  above 0, and
- (b) in leave-one-out, its mean agreement is at least the annotators' mean
  agreement (each annotator and the judge scored against the consensus of the
  other annotators, on the same units).

The rule asks whether a judge is at least as good as a typical annotator, which
is the job it replaces. A rule on the bootstrap CI lower bound was considered
and not adopted: with 44-57 outputs per half it would reject judges on sample
size alone. Bootstrap 95% CIs (resampling outputs, 2000 draws) are reported
next to the result as descriptive numbers, not as a criterion. A judge that is
not trusted is reported, and its results are marked exploratory, as was already
decided for prisma's mcq judge (2026-11-03). Prisma's mcq judge stays
exploratory whatever validation shows: its human reference is near chance, so
passing (b) would mean little.

Validation result (2026-11-07, `low`, scored after the rule was committed):
trusted - incident checkeval, incident mcq, prisma checkeval; not trusted,
exploratory - ledgercore mcq, prisma mcq. Ledgercore checkeval is not
assessable on validation: every unit's human consensus and judge verdict was
"yes", so kappa is undefined and the rule cannot decide. It is still used in the
tests and reported as not assessable on validation (user, 2026-11-07). Details:
`docs/judge_calibration.md` section 7c.

The judge is `gemini-3.8-flash`, frozen across every version and model it
scores. It sends no temperature (provider-default sampling, as for the agents);
its only frozen setting besides the model is the thinking level
(`JUDGE_REASONING_EFFORT`), stamped on every verdict.

The thinking level is chosen by a rule fixed on 2026-10-28, before any
calibration verdict existed:

- Candidates: provider-default thinking and `low`.
- Both judge the calibration half only (`scripts/calibration/run_calibration_judges.sh`);
  the validation half is never judged by the losing setting.
- Score of a setting: for each of the 6 judges (checkeval + mcq per agent), the
  judge-vs-human agreement with the statistic Human Annotation assigns to its
  criteria; the score is the unweighted mean over the 6.
- One setting for all judges. The higher score wins; if the two differ by less
  than 0.05, `low` wins, since it is cheaper.
- The setting is chosen before any judge prompt is adjusted. Adjustments are
  then made on the calibration half with the chosen setting, and the final
  judge runs once on the validation half, which is where agreement is reported.

Result (2026-11-07, all 6 judges): `low` wins, 0.445 against 0.424 for the
default setting, under the 0.05 margin. One incident output is left out of that
comparison because the default judge ran out of tokens on it
(`docs/judge_calibration.md` section 5b).

Any future judge replacement should be validated against the same calibration dataset.

Human Annotation

Human annotation is used for judge calibration. Cosine similarity threshold
calibration was dropped: stability is interpreted as a ranking between versions,
not against a threshold, so there is no threshold to calibrate.

Plan:

- One dataset per agent, not per judge. An annotator reads an output once and
  answers every criterion that applies to it.
- Calibration is per judge, not per criterion: each agent has a `checkeval`
  judge and an `mcq` judge, and each judge is calibrated, validated and
  trusted (or not) as a unit, with one agreement number over the criteria it
  asks.
  A criterion used by a single case is fine.
- 5 annotators per dataset
- Label Studio for data collection
- Separate calibration/validation split for thesis-grade judge validation
  (nothing is trained: judges are adjusted on one half, agreement is reported
  on the other)
- Sample to a per-criterion floor rather than uniformly over outputs, so narrow
  criteria clear the minimum needed for a usable agreement statistic. The
  dossier-specific `caveat_*` family in prisma is pooled into one criterion:
  the ten share an option scale and `min_acceptable`, differing only in stem.
- The calibration pool spans prompt versions, not only baseline - judge
  reliability matters most on the regression versions

Agreement statistics, chosen by judge type:

- `checkeval` (binary): Fleiss' Kappa
- `mcq`: ordinal Krippendorff's alpha on the rung index, for every MCQ - gate
  or drift channel alike (decided 2026-10-28). The judge is calibrated as an
  instrument that places outputs on a ladder; where a case puts
  `min_acceptable` is a property of the case, not of the judge, so it plays no
  part in calibration. This also gives each mcq judge a single statistic even
  when it mixes gates and drift channels (prisma's does).
  Alpha is computed within each criterion and averaged weighted by unit count
  (`per_criterion_alpha`, decided 2026-11-03). Alpha pooled across criteria is
  inflated when they sit at different heights of their ladders: on prisma it
  read 0.655 while both criteria were negative. A deviation from the
  pre-registered pooled statistic, decided on calibration-half results before
  validation was read; it does not change the thinking-level choice. Pooled
  alpha and a per-criterion table (exact, within-one-rung, signed offset) are
  printed as diagnostics only. Full history: `docs/judge_calibration.md`.

Plain Fleiss' Kappa on a 5-point ordinal scale is wrong - it scores adjacent
rungs as total disagreement, identical to the two extremes. Alpha rather than
weighted kappa because weighted kappa is defined for two raters.

Statistical Analysis

Use:

- Wilcoxon signed-rank test instead of t-tests, unit = test case, with Holm
  correction per family (one metric x one experiment). The planned comparisons
  are fixed in `experiments/comparisons.yaml`; anything not listed there is
  exploratory (`metrics/comparisons.py`)

Bradley-Terry was dropped (decided 2026-11-15). It was planned to break ties
between versions on the same MCQ rung, and the fit was never built; the mcq
judges it would have relied on are mostly exploratory or not trusted, and the
tie-breaking run was never used. No ranking of versions or configurations is
fitted from pairwise comparisons.

Pairwise judging survives as an exploratory, post-hoc check of one version
against baseline on one question (`run_pairwise.py`, questions in
`agents/<agent>/pairwise.yaml`, response forms in `metrics/pairwise_forms.py`):
pairs within one anchor, paired by run number, both orderings, a win only when
both agree, with a null control (two baseline runs). A question may also turn on
a padding control (baseline vs itself plus a restatement of its code), which
measures length bias. Counts are reported descriptively, with no test. The
pairwise judge has no human calibration. Questions are fixed in the agent's
results notes before any verdict. Two were run:

- ledgercore `explanation_contract` informativeness, with the padding control
  (`docs/results_ledgercore.md` 4.6).
- prisma `engagement_push` engagement, without padding (brief length barely
  moves between versions), plus a secondary reading on pairs where neither
  brief invents details (`docs/results_prisma.md` 3.3.1).

Prisma also has a post-hoc checkeval of the style marks the prompt versions ask
for (`scripts/experiment/run_posthoc_checkeval.py`, criteria in
`agents/prisma/posthoc_checkeval.yaml`): one criterion per call, verdicts kept
in `storage/posthoc_checkeval/` and never fed into a pass rate or gate. It is
exploratory too: the criteria were written after the outputs had been read, and
there is no human calibration (`docs/results_prisma.md` 5.4).

Important Guidance

When discussing this project:

- Focus on experimental rigor
- Prefer simple, explainable evaluation methods
- Prioritize reproducibility over sophistication
- Challenge methodology when necessary
- Consider undergraduate-thesis scope constraints
- Favor 3 well-executed agents over broader but weaker experiments
- Prefer practical implementation advice over theoretical complexity
