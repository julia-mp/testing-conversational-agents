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

The study uses 3 agents:

1. Code generation agent
   - Functional correctness verified through automated unit tests.

2. Tool-using agent (financial analyst style)
   - Evaluated through deterministic assertions, tool-call validation, and LLM judges.

3. Text review agent
   - Evaluated through deterministic assertions and LLM judges.

RAG agents were intentionally excluded because the tool-using agent already covers external information integration while avoiding additional infrastructure complexity.

Models

Target configuration:

- 2 proprietary models from different families (e.g. GPT and Claude)
- 1 open-source model (e.g. Llama or Mistral)

If open-source hosting becomes impractical, using 3 proprietary models is acceptable.

Prompt Strategy

Prompt versions are designed for regression testing, not prompt-engineering benchmarking.

Each agent has 2-3 prompt versions.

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
- JSON for execution results
- Support for repeated runs and statistical analysis

Avoid unnecessary dependencies and heavyweight evaluation frameworks unless they provide clear methodological value.

Test Case Structure

Each test case contains:

- System prompt
- Conversation context
- User input
- Task description
- Reference answer
- Validation criteria

Validation uses a hybrid oracle:

- Deterministic assertions
- Semantic similarity
- Tool-call verification when applicable

Functional Regression Metrics

Primary metrics:

- Pass Rate
- Pass@k using the Chen et al. estimator
- Tool-call correctness
- Semantic similarity

BLEU and ROUGE are likely being removed because of their weak correlation with human judgments for open-ended generation tasks.

Behavioral Drift Metrics

- Response length
- Format adherence
- Tone/formality
- Semantic similarity across versions
- Intra-version stability

Intra-version stability is measured through average pairwise cosine similarity of sentence-transformer embeddings across repeated executions.

LLM-as-a-Judge

The thesis uses LLM judges inspired by CheckEval-style approaches rather than relying heavily on DeepEval.

Judges must be calibrated against human annotations before being trusted.

Any future judge replacement should be validated against the same calibration dataset.

Human Annotation

Human annotation is used for:

1. Judge calibration
2. Cosine similarity threshold calibration

Plan:

- 5 annotators per dataset
- Fleiss' Kappa for agreement measurement
- Google Forms for data collection
- Separate train/validation split for thesis-grade judge validation

Statistical Analysis

Use:

- Wilcoxon signed-rank test instead of t-tests
- Bradley-Terry model for ranking configurations from pairwise comparisons

The Bradley-Terry ranking approach is inspired by Chatbot Arena methodology.

Important Guidance

When discussing this project:

- Focus on experimental rigor
- Prefer simple, explainable evaluation methods
- Prioritize reproducibility over sophistication
- Challenge methodology when necessary
- Consider undergraduate-thesis scope constraints
- Favor 3 well-executed agents over broader but weaker experiments
- Prefer practical implementation advice over theoretical complexity
