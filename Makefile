PY        ?= uv run python
CONFIG    ?=
RUN_ID    ?=
RAW_PATH  ?=
VERSION   ?=
CASE      ?=
AGENT     ?=
FILE      ?=
FIXTURE   ?=
MODEL     ?=
EXPERIMENT ?=
METRICS_CONFIG ?=
OUT       ?=
ARGS      ?=

CONFIGS_DIR := experiments/configs/pilot

# Scripts under scripts/*/ import top-level packages (core, evaluators, ...),
# so the repo root must be on PYTHONPATH.
export PYTHONPATH := .:$(PYTHONPATH)

# Flag helpers
OVERWRITE ?=
overwrite_flag := $(if $(OVERWRITE),--overwrite-processed,)
config_flag    := $(if $(CONFIG),--config $(CONFIG),)
run_id_flag    := $(if $(RUN_ID),--run-id $(RUN_ID),)
raw_path_flag  := $(if $(RAW_PATH),--raw-path $(RAW_PATH),)
case_flag      := $(if $(CASE),--case $(CASE),)
fixture_flag   := $(if $(FIXTURE),--fixture $(FIXTURE),)
model_flag     := $(if $(MODEL),--model $(MODEL),)
metrics_config_flag  := $(if $(METRICS_CONFIG),--config $(METRICS_CONFIG),)
metrics_out_flag     := $(if $(OUT),--out $(OUT),)
experiment_flag      := $(if $(EXPERIMENT),--experiment $(EXPERIMENT),)
allow_incomplete_flag := $(if $(ALLOW_INCOMPLETE),--allow-incomplete,)

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@echo "testing-conversational-agents - make targets"
	@echo
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'
	@echo
	@echo "Common variables: CONFIG, EXPERIMENT, RUN_ID, RAW_PATH, VERSION, CASE, AGENT, FILE, FIXTURE, MODEL, OVERWRITE=1"

# setup phase

.PHONY: install
install:
	uv sync

.PHONY: lock
lock:
	uv lock

# running experiments

.PHONY: run
run: ## Run generation + evaluation (CONFIG=... or omit to pick interactively)
	$(PY) run_experiment.py --mode all $(config_flag) $(overwrite_flag)

.PHONY: generate
generate: ## Run only the generation phase (model calls)
	$(PY) run_experiment.py --mode generate $(config_flag)

.PHONY: evaluate
evaluate: ## Run only the evaluation phase (EXPERIMENT=f1_ledgercore, or CONFIG=... with RUN_ID/RAW_PATH; OVERWRITE=1 to redo)
	$(PY) run_experiment.py --mode evaluate $(config_flag) $(experiment_flag) $(run_id_flag) $(raw_path_flag) $(overwrite_flag)

# Convenience shortcuts for the pilot configs
.PHONY: run-code-smoke run-code-comparison run-ledgercore-smoke run-incident-smoke run-prisma-smoke

run-ledgercore-pilot:
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/f1_ledgercore.yaml $(overwrite_flag)

run-prisma-pilot:
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/f1_prisma.yaml $(overwrite_flag)

run-ii-a-pilot:
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/f1_incident_a_rerun.yaml $(overwrite_flag)

run-ii-b-pilot:
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/f1_incident_b.yaml $(overwrite_flag)

# metrics phase
.PHONY: metrics
metrics: ## Compute metrics for a frozen (raw, processed) pair (EXPERIMENT=f1_ledgercore)
	$(PY) run_metrics.py --experiment $(EXPERIMENT) $(metrics_config_flag) $(metrics_out_flag) $(allow_incomplete_flag)

.PHONY: comparisons
comparisons: ## Wilcoxon + Holm over the planned comparisons, all experiments or EXPERIMENT=prompt_prisma
	$(PY) run_comparisons.py $(experiment_flag)

# scripts for when building cases

.PHONY: review
review: ## Run a case against the agent (VERSION=... [CASE=...])
	$(PY) scripts/cases/review_cases.py --version $(VERSION) $(case_flag)

.PHONY: list-versions
list-versions: ## List all available agent versions
	$(PY) scripts/cases/review_cases.py --list-versions

.PHONY: list-cases
list-cases: ## List all test cases for an agent (AGENT=...)
	$(PY) scripts/cases/review_cases.py --list-cases --agent $(AGENT)

.PHONY: inspect
inspect: ## Dump stored outputs + failed checks for one case (CASE=pr_201 [EXPERIMENT=f1_prisma_consolidated] [ARGS="--failed-only"])
	$(PY) scripts/cases/inspect_case.py $(CASE) $(experiment_flag) $(ARGS)

.PHONY: check-refs
check-refs: ## Validate reference_response against its own checks (AGENT=... [CASE=...]) - no API call
	$(PY) scripts/cases/check_reference_responses.py --agent $(AGENT) $(case_flag)

.PHONY: validate
validate: ## Pre-run gate: every agent's references must pass their own oracles - no API call
	$(PY) scripts/cases/check_reference_responses.py --all

# unit tests for the framework itself

.PHONY: unit
unit: ## Run the framework test suite
	$(PY) -m pytest -vv -rA framework_tests

.PHONY: unit-file
unit-file: ## Run one test file or package (FILE=framework_tests/evaluators)
	$(PY) -m pytest -vv -rA $(FILE)

# cleaning

.PHONY: clean
clean: ## Remove __pycache__ and pytest caches
	find . -path ./.venv -prune -o -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache
