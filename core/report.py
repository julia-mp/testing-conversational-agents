"""Console presentation for the runner.

Single home for the orchestration log lines printed during generation and
evaluation. Keep formatting (f-strings, `[tag]` prefixes, truncation) here so
the runner stays pure orchestration + IO. A data object that renders *itself*
(e.g. `EvaluationSummary.print_report`) is allowed to keep doing so — this
module is for the runner's own progress/result lines, not a catch-all.
"""

from models import Case, ExecutionResult
from models.agent_version import AgentVersion


def _truncate_text(text: str, max_chars: int = 800) -> str:
    stripped = text.strip()
    if len(stripped) <= max_chars:
        return stripped
    return stripped[:max_chars] + "\n... [truncated]"


def print_generation_progress(
    case: Case,
    version: AgentVersion,
    run_number: int,
) -> None:
    print(
        f"[generate][{case.id}] "
        f"version={version.name} "
        f"model={version.model} "
        f"prompt={version.prompt} "
        f"run={run_number}"
    )


def print_evaluation_warning(
    execution: ExecutionResult,
    warnings: list[str],
) -> None:
    print(
        f"[warn] case_id={execution.case_id} "
        f"run={execution.run_number} "
        f"version={execution.version} "
        f"warnings=" + ", ".join(warnings)
    )


def print_evaluation_failure(
    execution: ExecutionResult,
    checks: dict[str, bool],
) -> None:
    failed_checks = [name for name, passed in checks.items() if not passed]
    print(
        f"[fail] case_id={execution.case_id} "
        f"run={execution.run_number} "
        f"version={execution.version} "
        f"model={execution.model} "
        f"prompt={execution.prompt}"
    )
    print("[fail] failed_checks=" + ", ".join(failed_checks))
    # print("[fail] output:")
    # print(_truncate_text(execution.response))


def print_evaluation_counts(
    evaluated: int,
    skipped_with_error: int,
    skipped_invalid_case: int,
) -> None:
    print(
        f"[evaluate] evaluated={evaluated} "
        f"skipped_with_error={skipped_with_error} "
        f"skipped_invalid_case={skipped_invalid_case}"
    )
