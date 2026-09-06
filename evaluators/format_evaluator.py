import json
import re

from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, FormatSpec, FormatType, ToolCall


def _check_unified_diff(response: str, spec: FormatSpec) -> dict[str, bool]:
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


def _check_json_object(response: str, spec: FormatSpec) -> dict[str, bool]:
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
    if spec.keys is not None:
        checks["format_json_keys"] = set(obj.keys()) == set(spec.keys)
    return checks


_HEADLINE_TERMINATORS = ".!?…:;"


def _check_headline_body(response: str, spec: FormatSpec) -> dict[str, bool]:
    """Check that the response IS the artifact: a title line, then a body.

    This is a deliverable check, not a style check. It separates "the agent did
    not produce the requested artifact" - it argued about the task, prefaced it,
    or refused it - from "the agent produced it badly", which the content
    oracles then judge. Without it, a reply that talks about the artifact
    instead of writing it fails whatever content checks happen to reference
    text it never wrote (a recall fact, a required term), and the failure is
    recorded as if the content were wrong. The two are different behaviors and
    a regression report has to tell them apart.

    Shape only, so it stays agent-agnostic: the first non-empty line must not
    end like a sentence, and something must follow it. Length belongs to the
    `length` spec (`headline.max_words`), which already owns the word cap - a
    first line that is a whole prose sentence trips one check or the other.
    """
    lines = response.splitlines()
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is None:
        return {"format_headline_line": False, "format_body_present": False}
    headline = lines[first].strip()
    return {
        "format_headline_line": headline[-1] not in _HEADLINE_TERMINATORS,
        "format_body_present": any(line.strip() for line in lines[first + 1:]),
    }


# type -> (validator, the checks that say "this IS the artifact"). The shape
# checks are a subset: a validator may also emit content checks that a wrong
# artifact should not suppress (`format_json_keys`).
_FORMATS = {
    FormatType.UNIFIED_DIFF: (
        _check_unified_diff,
        ("format_diff_file_header", "format_diff_hunk_header"),
    ),
    FormatType.JSON_OBJECT: (
        _check_json_object,
        ("format_json_valid", "format_json_object"),
    ),
    FormatType.HEADLINE_BODY: (
        _check_headline_body,
        ("format_headline_line", "format_body_present"),
    ),
}


def deliverable_missing(response: str, test_case: Case) -> bool:
    """True when the case declares an artifact shape and the response is not it.

    Cases with no `format.type` declare no artifact shape, so nothing is
    suppressed for them.
    """
    if test_case.format is None or test_case.format.type is None:
        return False
    spec = test_case.format
    validator, shape_keys = _FORMATS[spec.type]
    checks = validator(response, spec)
    return any(checks.get(key) is False for key in shape_keys)


class FormatEvaluator(BaseEvaluator):
    """Check that a response conforms to a declared response-level format.

    Driven by the case's `format` spec (see `FormatSpec`, which validates the
    named types and compiles the regexes when the case loads).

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
        spec = test_case.format
        results: dict[str, bool] = {}

        if spec.type is not None:
            results.update(_FORMATS[spec.type][0](response, spec))

        for pattern in spec.must_match:
            results[f"format_must_match:{pattern}"] = (
                re.search(pattern, response, re.MULTILINE) is not None
            )

        for pattern in spec.must_not_match:
            results[f"format_must_not_match:{pattern}"] = (
                re.search(pattern, response, re.MULTILINE) is None
            )

        return EvaluatorResult(passed=all(results.values()), checks=results)


assert set(_FORMATS) == set(FormatType), "_FORMATS and FormatType have drifted apart"
