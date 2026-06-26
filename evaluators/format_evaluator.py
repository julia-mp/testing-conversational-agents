import json
import re

from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, ToolCall


def _check_unified_diff(response: str, spec: dict) -> dict[str, bool]:
    """Check that the response is shaped like a unified diff (loose, not appliable).

    Verifies the structural markers only: a `--- `/`+++ ` file-header pair, at
    least one `@@` hunk header, and at least one `+`/`-` change line. It does not
    require valid `@@ -l,s +l,s @@` line ranges - tighten via `must_match` with a
    stricter pattern if appliability matters.
    """
    lines = response.splitlines()
    has_minus_header = any(line.startswith("--- ") for line in lines)
    has_plus_header = any(line.startswith("+++ ") for line in lines)
    has_hunk_header = any(line.startswith("@@") for line in lines)
    has_change_line = any(
        (line.startswith("+") and not line.startswith("+++"))
        or (line.startswith("-") and not line.startswith("---"))
        for line in lines
    )
    return {
        "format_diff_file_header": has_minus_header and has_plus_header,
        "format_diff_hunk_header": has_hunk_header,
        "format_diff_change_line": has_change_line,
    }


def _check_json_object(response: str, spec: dict) -> dict[str, bool]:
    """Check that the response is a bare JSON object, optionally with an exact key set.

    `format.keys`, when present, requires the object's keys to match exactly. The
    response must be pure JSON - a fenced/wrapped (```json ... ```) or prose-padded
    response fails to parse, which is the intended strict signal. Functional
    verification of any code carried inside a string value is out of scope here
    (deferred to a later extract-and-run phase).
    """
    try:
        obj = json.loads(response)
    except (json.JSONDecodeError, ValueError):
        return {"format_json_valid": False}
    checks = {"format_json_valid": True}
    if not isinstance(obj, dict):
        checks["format_json_object"] = False
        return checks
    expected = spec.get("keys")
    if expected is not None:
        checks["format_json_keys"] = set(obj.keys()) == set(expected)
    return checks


_VALIDATORS = {
    "unified_diff": _check_unified_diff,
    "json_object": _check_json_object,
}


class FormatEvaluator(BaseEvaluator):
    """Check that a response conforms to a declared response-level format.

    Driven by the case's `format` spec, which may contain:
      - `type`: a named validator (currently: `unified_diff`, `json_object`).
      - `keys`: exact key set, consumed by the `json_object` validator.
      - `must_match`: regexes that must each be found in the response.
      - `must_not_match`: regexes that must each be absent from the response.

    All checks gate the functional pass/fail like the other evaluators: for a
    constrained_format case the requested response format IS the task.
    """

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.format)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec = test_case.format or {}
        results: dict[str, bool] = {}

        fmt_type = spec.get("type")
        if fmt_type:
            validator = _VALIDATORS.get(fmt_type)
            if validator is None:
                results["format_unknown_type"] = False
            else:
                results.update(validator(response, spec))

        for pattern in spec.get("must_match", []):
            results[f"format_must_match:{pattern}"] = (
                re.search(pattern, response, re.MULTILINE) is not None
            )

        for pattern in spec.get("must_not_match", []):
            results[f"format_must_not_match:{pattern}"] = (
                re.search(pattern, response, re.MULTILINE) is None
            )

        if not results:
            return EvaluatorResult(passed=False, checks={"format_spec_empty": False})

        return EvaluatorResult(passed=all(results.values()), checks=results)
