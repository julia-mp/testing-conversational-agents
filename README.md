# testing-conversational-agents

Automated regression testing for LLM-based conversational agents.

## Setup

This project uses [uv](https://docs.astral.sh/uv/) to manage the Python environment.

```bash
# install uv once
curl -LsSf https://astral.sh/uv/install.sh | sh

# create/sync the locked environment (.venv) from pyproject.toml + uv.lock
uv sync          # or: make install
```

Run commands inside the environment with `uv run ...`, or activate it once:

```bash
source .venv/bin/activate
```

The `Makefile` wraps everything through `uv run`, so you don't need to activate
manually. Run `make help` to list all targets.

## API keys

Create a `.env` file in the repo root with the keys for the models you call:

```
OPENAI_API_KEY=...
GEMINI_API_KEY=...
```

## Running experiments

Experiments are driven by YAML configs in `experiments/configs/pilot/`.

```bash
# generation + evaluation in one shot, pick config interactively
make run

# run a specific config
make run CONFIG=experiments/configs/pilot/code_prompt_comparison.yaml

# pilot shortcuts
make run-code-smoke
make run-code-comparison
make run-ledgercore-smoke
make run-incident-smoke

# only the generation phase (model calls)
make generate CONFIG=...

# only evaluation, from an experiments/metrics.yaml entry
make evaluate EXPERIMENT=f1_ledgercore

# only evaluation for a known run of a config (RUN_ID or RAW_PATH); OVERWRITE=1 to redo
make evaluate CONFIG=... RUN_ID=20260531_201530
make evaluate CONFIG=... RAW_PATH=storage/raw/code_prompt_comparison_20260531_201530.jsonl OVERWRITE=1
```

Equivalent to calling `uv run python run_experiment.py --mode {all,generate,evaluate} ...` directly.

## Case authoring / review

```bash
# discover what exists
make list-versions
make list-cases AGENT=ledgercore

# run a case (or all cases) against the agent — calls the model, then runs the evaluators
make review VERSION=lc_baseline_sonnet46 CASE=lc_001
make review VERSION=lc_baseline_sonnet46            # all cases

# validate a case's reference_response against its own checks — no API call, no model
make check-refs AGENT=ledgercore CASE=lc_001
make check-refs AGENT=ledgercore                    # all cases
```

## Smoke test

```bash
# watch the Incident Investigator run one case end-to-end
make smoke FIXTURE=... MODEL=...
```

## Unit Tests

```bash
make unit                                            # full framework suite
make unit-file FILE=framework_tests/evaluators/test_code_evaluator.py
make unit-file FILE=framework_tests/metrics                        # one package
```

## Storage layout

```
storage/raw/        raw LLM responses (ExecutionResult JSONL, one per run)
storage/processed/  evaluation results (EvaluationResult JSONL, one per run)
```

Files are named `{experiment_name}_{run_id}.jsonl`, with `run_id` as `YYYYMMDD_HHMMSS`.
