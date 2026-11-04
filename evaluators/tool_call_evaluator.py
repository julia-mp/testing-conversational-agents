from collections import Counter
from typing import Any

from evaluators.base import BaseEvaluator
from models import (
    Case,
    EvaluatorResult,
    RequiredToolCall,
    ToolCall,
    ToolCallGroup,
    is_tool_error,
)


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
        payloads = [v for v in result.values() if isinstance(v, list)]
        return bool(payloads) and not any(payloads)
    if isinstance(result, (list, str)):
        return not result
    return False


def _row_matches(expected: dict[str, Any], row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    for key, want in expected.items():
        if key not in row:
            return False
        have = row[key]
        if isinstance(want, str) and isinstance(have, str):
            if want.lower() not in have.lower():
                return False
        elif want != have:
            return False
    return True


def _result_contains(result: Any, expected: dict[str, Any]) -> bool:
    """True if one row of the result's list payload matches every expected field."""
    if isinstance(result, dict):
        rows = [row for v in result.values() if isinstance(v, list) for row in v]
    elif isinstance(result, list):
        rows = result
    else:
        return False
    return any(_row_matches(expected, row) for row in rows)


def _satisfies(required: RequiredToolCall, call: ToolCall) -> bool:
    """True if one actual call meets a requirement: same tool, no error, every
    constrained arg present and matching, and a non-empty result when asked for.

    An error and an empty result are different outcomes. An errored call never
    ran its query, so it never counts. An empty result is often the finding
    itself, so it counts unless `result_not_empty` says the check asserts that something was found.
    `result_contains` is stricter still: a specific row must be among those returned.
    """
    if call.name != required.tool or is_tool_error(call.result):
        return False
    if not all(
        key in call.arguments and _arg_matches(constraint, call.arguments[key])
        for key, constraint in required.args.items()
    ):
        return False
    if required.result_contains and not _result_contains(call.result, required.result_contains):
        return False
    return not (required.result_not_empty and _result_is_empty(call.result))


def _narrow_result(result: Any, key: str, target: Any) -> Any:
    """The part of a batched result that belongs to one target.

    Rows in a list payload that carry `key` are kept only when it names
    `target`; rows without it cannot be attributed and are kept.
    """
    if not isinstance(result, dict) or is_tool_error(result):
        return result

    def belongs(row: Any) -> bool:
        return not isinstance(row, dict) or key not in row or _arg_matches(target, row[key])

    return {
        k: [row for row in v if belongs(row)] if isinstance(v, list) else v
        for k, v in result.items()
    }


def _single_target_readings(call: ToolCall) -> list[ToolCall]:
    """Every one-target reading of a call: one per list-argument member, each
    with its result narrowed to that target."""
    readings = [call]
    for key, value in call.arguments.items():
        if isinstance(value, list):
            readings = [
                r.model_copy(
                    update={
                        "arguments": {**r.arguments, key: item},
                        "result": _narrow_result(r.result, key, item),
                    }
                )
                for r in readings
                for item in value
            ]
    return readings


def _coverage_slots(calls: list[ToolCall]) -> list[tuple[int, ToolCall]]:
    """The (call index, one-target call) pairs a trace covers.

    A call that names several targets at once covers each of them, so it offers
    one slot per target and can meet that many requirements
    """
    return [
        (idx, reading)
        for idx, call in enumerate(calls)
        for reading in _single_target_readings(call)
    ]


def _match_required(
    required: list[RequiredToolCall], calls: list[ToolCall]
) -> dict[int, int]:
    """Map {requirement index: call index}, each target covered at most once.

    Maximum bipartite matching (Kuhn's augmenting path), not a greedy pass: when
    two requirements can match the same call - one broad, one specific - greedy
    can spend the shared call on the wrong one and report a requirement as
    unmet that the trace actually satisfies. That false miss would be recorded
    as a functional regression, so the matching has to be exact.
    """
    slots = _coverage_slots(calls)
    candidates = [
        [j for j, (_, call) in enumerate(slots) if _satisfies(req, call)]
        for req in required
    ]
    slot_owner: dict[int, int] = {}

    def claim(req_idx: int, visited: set[int]) -> bool:
        """Give `req_idx` a slot, re-homing the current owner if one exists."""
        for slot_idx in candidates[req_idx]:
            if slot_idx in visited:
                continue
            visited.add(slot_idx)
            owner = slot_owner.get(slot_idx)
            if owner is None or claim(owner, visited):
                slot_owner[slot_idx] = req_idx
                return True
        return False

    for req_idx in range(len(required)):
        claim(req_idx, set())

    return {req_idx: slots[slot_idx][0] for slot_idx, req_idx in slot_owner.items()}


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
    """Order-independent oracle for an agent's tool use; see `ExpectedToolCallsSpec`."""

    def should_run(self, test_case: Case) -> bool:
        spec = test_case.expected_tool_calls
        return bool(spec and (spec.required or spec.one_of))

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.expected_tool_calls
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
