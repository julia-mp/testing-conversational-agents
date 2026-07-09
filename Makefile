# Makefile for testing-conversational-agents
#
# Override variables on the command line, e.g.:
#   make run CONFIG=experiments/configs/pilot/code_prompt_comparison.yaml
#   make review VERSION=lc_baseline_sonnet46 CASE=lc_001
#   make evaluate RUN_ID=20260531_201530 OVERWRITE=1

# ---- Configuration -----------------------------------------------------------
# Run everything through uv so the project's locked environment (.venv + uv.lock)
# is used and kept in sync automatically.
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

CONFIGS_DIR := experiments/configs/pilot

# Scripts under scripts/ import top-level packages (core, evaluators, ...),
# so the repo root must be on PYTHONPATH.
export PYTHONPATH := .:$(PYTHONPATH)

# Flag helpers (set on the command line to enable)
OVERWRITE ?=
overwrite_flag := $(if $(OVERWRITE),--overwrite-processed,)
config_flag    := $(if $(CONFIG),--config $(CONFIG),)
run_id_flag    := $(if $(RUN_ID),--run-id $(RUN_ID),)
raw_path_flag  := $(if $(RAW_PATH),--raw-path $(RAW_PATH),)
case_flag      := $(if $(CASE),--case $(CASE),)
fixture_flag   := $(if $(FIXTURE),--fixture $(FIXTURE),)
model_flag     := $(if $(MODEL),--model $(MODEL),)

.DEFAULT_GOAL := help

# ---- Help --------------------------------------------------------------------
.PHONY: help
help: ## Show this help
	@echo "testing-conversational-agents - make targets"
	@echo
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'
	@echo
	@echo "Common variables: CONFIG, RUN_ID, RAW_PATH, VERSION, CASE, AGENT, FILE, FIXTURE, MODEL, OVERWRITE=1"

# ---- Setup -------------------------------------------------------------------
.PHONY: install
install: ## Create/sync the locked environment (.venv) from pyproject.toml + uv.lock
	uv sync

.PHONY: lock
lock: ## Re-resolve dependencies and update uv.lock
	uv lock

# ---- Smoke test --------------------------------------------------------------
.PHONY: smoke
smoke: ## Watch the Incident Investigator run one case end-to-end (FIXTURE=... MODEL=...)
	$(PY) scripts/smoke_incident.py $(fixture_flag) $(model_flag)

# ---- Experiments -------------------------------------------------------------
.PHONY: run
run: ## Run generation + evaluation (CONFIG=... or omit to pick interactively)
	$(PY) run_experiment.py --mode all $(config_flag) $(overwrite_flag)

.PHONY: generate
generate: ## Run only the generation phase (model calls)
	$(PY) run_experiment.py --mode generate $(config_flag)

.PHONY: evaluate
evaluate: ## Run only the evaluation phase (RUN_ID=... or RAW_PATH=...; OVERWRITE=1 to redo)
	$(PY) run_experiment.py --mode evaluate $(config_flag) $(run_id_flag) $(raw_path_flag) $(overwrite_flag)

# Convenience shortcuts for the pilot configs
.PHONY: run-code-smoke run-code-comparison run-ledgercore-smoke run-incident-smoke run-prisma-smoke
run-code-smoke: ## Run the code_functional_smoke pilot config
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/code_functional_smoke.yaml $(overwrite_flag)

run-code-comparison: ## Run the code_prompt_comparison pilot config
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/code_prompt_comparison.yaml $(overwrite_flag)

run-ledgercore-smoke: ## Run the ledgercore_simple_smoke pilot config
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/ledgercore_simple_smoke.yaml $(overwrite_flag)

run-incident-smoke: ## Run the incident_red_herring_smoke pilot config
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/incident_red_herring_smoke.yaml $(overwrite_flag)

run-prisma-smoke: ## Run the prisma_overclaim_smoke pilot config
	$(PY) run_experiment.py --mode all --config $(CONFIGS_DIR)/prisma_overclaim_smoke.yaml $(overwrite_flag)

# ---- Case authoring / review -------------------------------------------------
.PHONY: review
review: ## Run a case against the agent (VERSION=... [CASE=...])
	$(PY) scripts/review_cases.py --version $(VERSION) $(case_flag)

.PHONY: list-versions
list-versions: ## List all available agent versions
	$(PY) scripts/review_cases.py --list-versions

.PHONY: list-cases
list-cases: ## List all test cases for an agent (AGENT=...)
	$(PY) scripts/review_cases.py --list-cases --agent $(AGENT)

.PHONY: check-refs
check-refs: ## Validate reference_response against its own checks (AGENT=... [CASE=...]) - no API call
	$(PY) scripts/check_reference_responses.py --agent $(AGENT) $(case_flag)

# ---- Tests -------------------------------------------------------------------
.PHONY: test
test: ## Run the framework test suite
	$(PY) -m pytest -vv -rA framework_tests

.PHONY: test-file
test-file: ## Run a single test file (FILE=framework_tests/test_code_evaluator.py)
	$(PY) -m pytest -vv -rA $(FILE)

# ---- Housekeeping ------------------------------------------------------------
.PHONY: clean
clean: ## Remove __pycache__ and pytest caches
	find . -path ./.venv -prune -o -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache
