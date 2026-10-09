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

This functional regression vs. behavioral drift distinction is the main conceptual contribution of the work.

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
- Generation configuration (temperature omitted; max_tokens held constant
  across all versions of a given agent)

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

RAG agents were intentionally excluded because the tool-using agent already covers external information integration while avoiding additional infrastructure complexity.

Models

Target configuration:

- 2 proprietary models from different families (e.g. GPT and Claude)
- 1 open-source model (e.g. Llama or Mistral)

If open-source hosting becomes impractical, using 3 proprietary models is acceptable.

Prompt Strategy

Prompt versions are designed for regression testing, not prompt-engineering benchmarking.

Each agent has 3-4 prompt versions: `ledgercore` and `incident_investigator`
3 each, `prisma` 4.

At least one version intentionally introduces a known regression so the framework can demonstrate that it detects the problem.

The goal is not to answer "which prompt is best?" but rather "can the framework detect meaningful behavioral and functional changes?"

Execution Strategy

Each configuration is executed 5 times initially.

A pilot variance analysis is performed before the main experiment.

If variance is high, only specific configurations may receive additional runs.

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
- Tool-call correctness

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

A generic tone/formality judge was considered and dropped. The anchored,
agent-specific rubrics discriminate better, and every extra criterion costs a
full round of human calibration. Generic drift belongs in the deterministic
layer, which is also where cross-agent comparability lives: judge-based drift
dimensions are compared within an agent, never across agents.

Intra-version stability is the mean pairwise cosine similarity of response
embeddings across repeated executions of one (version, case) cell, using a
hosted encoder (`text-embedding-3-small`) by default. The local
sentence-transformers backend is an optional dependency group, kept for the
open-weights cross-check that defends the hosted numbers
(`scripts/embedding_sensitivity.py`). Absolute values are not interpretable;
only the ordering between versions is claimed.

Cross-version semantic similarity is still planned - once responses are embedded
for stability it is nearly free to compute.

LLM-as-a-Judge

The thesis uses LLM judges inspired by CheckEval-style approaches. DeepEval was
considered and not adopted.

Criteria live in `agents/<agent>/judges.yaml` in two forms: `checkeval` (binary
questions) and `mcq` (ordinal ladders). An MCQ is a **gate** when
`min_acceptable` sits above the lowest rung, and a **drift channel** when it
sits at the lowest.

Judges must be calibrated against human annotations before being trusted.

Any future judge replacement should be validated against the same calibration dataset.

Human Annotation

Human annotation is used for judge calibration. Cosine similarity threshold
calibration was dropped: stability is interpreted as a ranking between versions,
not against a threshold, so there is no threshold to calibrate.

Plan:

- One dataset per agent, not per judge. An annotator reads an output once and
  answers every criterion that applies to it; agreement is computed per
  criterion.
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

Agreement statistics, chosen by how the criterion is used:

- `checkeval` (binary): Fleiss' Kappa
- `mcq` as a gate: binarize at `min_acceptable`, then Fleiss' Kappa. This is
  also the form that feeds pass rate.
- `mcq` as a drift channel: the ordinal rung is the measurement, so use
  ordinal-weighted Kappa or Krippendorff's alpha.

Plain Fleiss' Kappa on a 5-point ordinal scale is wrong - it scores adjacent
rungs as total disagreement, identical to the two extremes.

Statistical Analysis

Use:

- Wilcoxon signed-rank test instead of t-tests
- Bradley-Terry model over pairwise comparisons, fit per behavioral dimension

The Bradley-Terry ranking approach is inspired by Chatbot Arena methodology.

Its scope is an open decision. What is built (`run_pairwise.py`) narrows it to
breaking ties between versions that landed on the same MCQ rung, one fit per
dimension; the fit itself is not implemented yet. The broader use - ranking all
configurations from pairwise comparisons - would cost two API calls per
comparison across the full grid and is not currently planned.

Important Guidance

When discussing this project:

- Focus on experimental rigor
- Prefer simple, explainable evaluation methods
- Prioritize reproducibility over sophistication
- Challenge methodology when necessary
- Consider undergraduate-thesis scope constraints
- Favor 3 well-executed agents over broader but weaker experiments
- Prefer practical implementation advice over theoretical complexity
