from __future__ import annotations

from typing import Any

from evaluators.base import BaseEvaluator
from models import (
    Case,
    EvaluatorResult,
    ToolCall,
    ForbiddenToolCall,
    RequiredToolCall,
    ToolCallGroup,
)


def _arg_matches(constraint: Any, actual: Any) -> bool:
    """True if a single actual argument value satisfies one arg constraint."""
    if isinstance(constraint, dict) and "any_of" in constraint:
        actual_str = str(actual).lower()
        return any(str(candidate).lower() in actual_str for candidate in constraint["any_of"])
    if isinstance(constraint, str) and isinstance(actual, str):
        return constraint.lower() == actual.lower()
    return constraint == actual


def _args_match(constraint_args: dict[str, Any], call: ToolCall) -> bool:
    """True if every constrained arg is present on `call` and matches."""
    for key, constraint in constraint_args.items():
        if key not in call.arguments:
            return False
        if not _arg_matches(constraint, call.arguments[key]):
            return False
    return True


def _result_is_empty(result: Any) -> bool:
    if result is None:
        return False
    if isinstance(result, dict):
        if "error" in result:
            return True
        payloads = [v for v in result.values() if isinstance(v, list)]
        return bool(payloads) and not any(payloads)
    if isinstance(result, (list, str)):
        return not result
    return False


def _required_satisfied_by(required: RequiredToolCall, call: ToolCall) -> bool:
    if call.name != required.tool or not _args_match(required.args, call):
        return False
    return not (required.result_not_empty and _result_is_empty(call.result))


def _forbidden_hits(forbidden: ForbiddenToolCall, call: ToolCall) -> bool:
    if call.name != forbidden.tool:
        return False
    # No args constraint => any call to this tool is forbidden.
    return forbidden.args is None or _args_match(forbidden.args, call)


def _match_required(
    required: list[RequiredToolCall],
    calls: list[ToolCall],
) -> dict[int, int]:
    """Maximum bipartite matching of required entries to actual calls.

    Returns a map {required_index: call_index} covering as many required entries
    as possible. Uses Kuhn's augmenting-path algorithm; traces are tiny so the
    O(V*E) cost is irrelevant, and it avoids the false failures a greedy match
    would produce when arg constraints overlap.
    """
    candidates = {
        i: [j for j, call in enumerate(calls) if _required_satisfied_by(req, call)]
        for i, req in enumerate(required)
    }
    call_to_required: dict[int, int] = {}

    def augment(req_idx: int, visited: set[int]) -> bool:
        for call_idx in candidates[req_idx]:
            if call_idx in visited:
                continue
            visited.add(call_idx)
            owner = call_to_required.get(call_idx)
            if owner is None or augment(owner, visited):
                call_to_required[call_idx] = req_idx
                return True
        return False

    for req_idx in range(len(required)):
        augment(req_idx, set())

    return {req_idx: call_idx for call_idx, req_idx in call_to_required.items()}


def _occurrence_labels(tools: list[str]) -> list[str]:
    """Label each tool, disambiguating repeats by 1-based occurrence.

    `['a', 'b', 'a'] -> ['a#1', 'b', 'a#2']`; a tool that appears once stays
    bare. Used for both `required` and `must_not_call` so their check names
    follow a single scheme.
    """
    totals: dict[str, int] = {}
    for tool in tools:
        totals[tool] = totals.get(tool, 0) + 1
    seen: dict[str, int] = {}
    labels: list[str] = []
    for tool in tools:
        seen[tool] = seen.get(tool, 0) + 1
        labels.append(tool if totals[tool] == 1 else f"{tool}#{seen[tool]}")
    return labels


def _group_label(group: ToolCallGroup) -> str:
    """Human-readable check name for a one_of group: its `name` if set, else the
    alternatives' tool names joined by `|` (e.g. `search_logs|search_runbook`)."""
    return group.name or "|".join(req.tool for req in group.any_of)


class ToolCallEvaluator(BaseEvaluator):
    def should_run(self, test_case: Case) -> bool:
        spec = test_case.tool_calls
        return bool(spec and (spec.required or spec.one_of or spec.must_not_call))

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.tool_calls
        calls = tool_calls or []
        checks: dict[str, bool] = {}
        warnings: list[str] = []

        required = spec.required
        matched = _match_required(required, calls)

        # One gating check per required entry; label repeats per tool for clarity.
        for req_idx, label in enumerate(_occurrence_labels([req.tool for req in required])):
            checks[f"tool_required:{label}"] = req_idx in matched

        group_consumed: set[int] = set()
        for group in spec.one_of:
            g_matched = _match_required(group.any_of, calls)
            checks[f"tool_one_of:{_group_label(group)}"] = (
                len(g_matched) >= group.min_required
            )
            group_consumed |= set(g_matched.values())

        # Forbidden calls: any matching actual call is a hard failure.
        forbidden_labels = _occurrence_labels([f.tool for f in spec.must_not_call])
        for forbidden, label in zip(spec.must_not_call, forbidden_labels):
            checks[f"tool_forbidden:{label}"] = not any(
                _forbidden_hits(forbidden, call) for call in calls
            )

        # Extra calls: actual calls consumed by neither a required match nor a
        # group match. A forbidden call is already a failure, so don't also warn.
        consumed = set(matched.values()) | group_consumed
        for call_idx, call in enumerate(calls):
            if call_idx in consumed:
                continue
            if any(_forbidden_hits(f, call) for f in spec.must_not_call):
                continue
            warnings.append(f"extra_tool_call:{call.name}")

        return EvaluatorResult(
            passed=all(checks.values()),
            checks=checks,
            warnings=warnings,
        )
