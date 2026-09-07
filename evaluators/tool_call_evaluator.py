from collections import Counter
from typing import Any

from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, RequiredToolCall, ToolCall, ToolCallGroup


def _arg_matches(constraint: Any, actual: Any) -> bool:
    """True if a single actual argument value satisfies one arg constraint.

    A list-valued argument satisfies a scalar constraint when any of its members
    does. Tools that take several targets in one call cover each of them, so a
    requirement written for one target is met by the batch that included it.
    """
    if isinstance(actual, list) and not isinstance(constraint, list):
        return any(_arg_matches(constraint, item) for item in actual)
    if isinstance(constraint, dict) and "any_of" in constraint:
        actual_str = str(actual).lower()
        return any(str(c).lower() in actual_str for c in constraint["any_of"])
    if isinstance(constraint, str) and isinstance(actual, str):
        return constraint.lower() == actual.lower()
    return constraint == actual


def _result_is_empty(result: Any) -> bool:
    if isinstance(result, dict):
        if "error" in result:
            return True
        payloads = [v for v in result.values() if isinstance(v, list)]
        return bool(payloads) and not any(payloads)
    if isinstance(result, (list, str)):
        return not result
    return False


def _satisfies(required: RequiredToolCall, call: ToolCall) -> bool:
    """True if one actual call meets a requirement: same tool, every constrained
    arg present and matching, and a non-empty result when asked for."""
    if call.name != required.tool:
        return False
    if not all(
        key in call.arguments and _arg_matches(constraint, call.arguments[key])
        for key, constraint in required.args.items()
    ):
        return False
    return not (required.result_not_empty and _result_is_empty(call.result))


def _match_required(
    required: list[RequiredToolCall], calls: list[ToolCall]
) -> dict[int, int]:
    """Map {requirement index: call index}, each actual call used at most once.

    Maximum bipartite matching (Kuhn's augmenting path), not a greedy pass: when
    two requirements can match the same call - one broad, one specific - greedy
    can spend the shared call on the wrong one and report a requirement as
    unmet that the trace actually satisfies. That false miss would be recorded
    as a functional regression, so the matching has to be exact.
    """
    candidates = [
        [j for j, call in enumerate(calls) if _satisfies(req, call)] for req in required
    ]
    call_owner: dict[int, int] = {}

    def claim(req_idx: int, visited: set[int]) -> bool:
        """Give `req_idx` a call, re-homing the current owner if one exists."""
        for call_idx in candidates[req_idx]:
            if call_idx in visited:
                continue
            visited.add(call_idx)
            owner = call_owner.get(call_idx)
            if owner is None or claim(owner, visited):
                call_owner[call_idx] = req_idx
                return True
        return False

    for req_idx in range(len(required)):
        claim(req_idx, set())

    return {req_idx: call_idx for call_idx, req_idx in call_owner.items()}


def _occurrence_labels(tools: list[str]) -> list[str]:
    """Label each tool, disambiguating repeats by 1-based occurrence.

    `['a', 'b', 'a'] -> ['a#1', 'b', 'a#2']`; a tool that appears once stays bare.
    """
    totals, seen = Counter(tools), Counter()
    labels: list[str] = []
    for tool in tools:
        seen[tool] += 1
        labels.append(tool if totals[tool] == 1 else f"{tool}#{seen[tool]}")
    return labels


def _group_label(group: ToolCallGroup) -> str:
    """Check name for a one_of group: its `name` if set, else the alternatives'
    tool names joined by `|` (e.g. `search_logs|search_runbook`)."""
    return group.name or "|".join(req.tool for req in group.any_of)


class ToolCallEvaluator(BaseEvaluator):
    """Order-independent oracle for an agent's tool use; see `ToolCallSpec`."""

    def should_run(self, test_case: Case) -> bool:
        spec = test_case.tool_calls
        return bool(spec and (spec.required or spec.one_of))

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.tool_calls
        calls = tool_calls or []
        checks: dict[str, bool] = {}

        # One gating check per required entry; label repeats per tool for clarity.
        matched = _match_required(spec.required, calls)
        labels = _occurrence_labels([req.tool for req in spec.required])
        for req_idx, label in enumerate(labels):
            checks[f"tool_required:{label}"] = req_idx in matched

        consumed = set(matched.values())
        for group in spec.one_of:
            group_matched = _match_required(group.any_of, calls)
            checks[f"tool_one_of:{_group_label(group)}"] = (
                len(group_matched) >= group.min_required
            )
            consumed |= set(group_matched.values())

        # Extra calls: actual calls consumed by neither a required nor a group
        # match. Drift, not a regression, so they land in warnings.
        warnings = [
            f"extra_tool_call:{call.name}"
            for call_idx, call in enumerate(calls)
            if call_idx not in consumed
        ]

        return EvaluatorResult(
            passed=all(checks.values()), checks=checks, warnings=warnings
        )
