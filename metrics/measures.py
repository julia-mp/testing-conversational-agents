"""Per-run derived measures.

Turns one joined run record into the numbers a run can support on its own:
how much it wrote, how it was shaped, how many tools it called, and how its
checks landed.

Two rules hold throughout:

* A measure that does not apply is omitted, never zeroed. An agent with no
  measures spec gets no field columns at all, so "this agent has no fields"
  can never be read as "this response had no fields".
* A measure that applies but found nothing is recorded honestly. Zero tool
  calls is 0, because the run really did call nothing; a missing enum field
  is None, because the value is unknown rather than absent.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.sections import split_sections
from metrics.pricing import Pricing
from models import MeasuresSpec, is_tool_error


def _verbosity(response: str | None) -> dict:
    text = response or ""
    return {
        "response_chars": len(text),
        "response_words": len(text.split()),
        "n_lines": len(text.splitlines()),
    }


def _tools(tool_calls: list[dict] | None) -> dict:
    calls = tool_calls or []
    names = [call.get("name", "") for call in calls]
    turns = {call.get("index") for call in calls if call.get("index") is not None}
    signatures = [
        (call.get("name", ""), json.dumps(call.get("arguments") or {}, sort_keys=True))
        for call in calls
    ]
    return {
        "n_tool_calls": len(calls),
        "n_distinct_tools": len(set(names)),
        "n_tool_errors": sum(is_tool_error(call.get("result")) for call in calls),
        "n_redundant_calls": len(signatures) - len(set(signatures)),
        "n_tool_turns": len(turns),
        # Unknown rather than zero when nothing was called
        "mean_batch_size": len(calls) / len(turns) if turns else None,
        # Order preserved
        "tool_sequence": names,
    }


def _truncation(record: dict) -> dict:
    """Whether the turn cap ended the run, for records that say."""
    if "tool_steps_exhausted" not in record:
        return {}
    measures = {"tool_steps_exhausted": bool(record["tool_steps_exhausted"])}
    if record.get("max_tool_steps") is not None:
        measures["max_tool_steps"] = record["max_tool_steps"]
    return measures


def _cost(record: dict, pricing: Pricing | None) -> dict:
    """What one run cost, when that is knowable."""
    if pricing is None:
        return {}
    value = pricing.cost_usd(
        record.get("model"), record.get("input_tokens"), record.get("output_tokens")
    )
    return {} if value is None else {"cost_usd": value}


def _outcome(record: dict) -> dict:
    checks = record.get("checks") or {}
    warnings = record.get("warnings") or []
    evaluator_checks = record.get("evaluator_checks") or {}
    return {
        "n_checks": len(checks),
        "n_failed_checks": sum(1 for passed in checks.values() if not passed),
        "failed_check_names": sorted(
            name for name, passed in checks.items() if not passed
        ),
        "n_warnings": len(warnings),
        "warning_names": sorted(warnings),
        "evaluator_passed": {
            name: all(sub.values()) for name, sub in evaluator_checks.items()
        },
    }


def _find_enum_value(body: str, allowed: list[str]) -> str | None:
    """First allowed value occurring in a field body, or None.

    Matched on word boundaries and resolved by position so a body like
    "medium - some evidence, not high enough to be conclusive" reports
    `medium` rather than whichever value happens to be checked first.
    """
    hits = []
    for value in allowed:
        match = re.search(rf"\b{re.escape(value)}\b", body, re.IGNORECASE)
        if match:
            hits.append((match.start(), value))
    return min(hits)[1] if hits else None


def _emitted_shape(sections: dict[str, str], spec: MeasuresSpec) -> str | None:
    """Which declared shape the response actually looks like, or None."""
    scores = {
        name: sum(
            1 for f in set(shape.fields) | set(shape.conditional) if f in sections
        )
        for name, shape in spec.shapes.items()
    }
    if not scores:
        return None
    best = max(scores.values())
    winners = [name for name, score in scores.items() if score == best]
    return winners[0] if best and len(winners) == 1 else None


def _structure(response: str | None, spec: MeasuresSpec, request_type: str | None) -> dict:
    resolved = spec.shape_for(request_type)
    if resolved is None:
        return {}
    expected_name, shape = resolved

    sections = split_sections(response or "", spec.field_vocabulary)
    present = [field for field in shape.fields if field in sections]
    conditional_present = [f for f in shape.conditional if f in sections]

    measures = {
        "fields_present": present,
        "n_fields_present": len(present),
        "field_coverage": len(present) / len(shape.fields) if shape.fields else None,
        "conditional_fields_present": conditional_present,
    }

    if spec.shaped:
        emitted = _emitted_shape(sections, spec)
        measures["shape_expected"] = expected_name
        measures["shape_emitted"] = emitted
        measures["shape_match"] = emitted == expected_name

    for field, allowed in spec.enums.items():
        body = sections.get(field)
        measures[f"enum_{field}"] = (
            _find_enum_value(body, allowed) if body is not None else None
        )
    return measures


def derive(
    record: dict,
    spec: MeasuresSpec | None,
    pricing: Pricing | None = None,
) -> dict:
    """Return the derived measures for one joined run record."""
    measures = {
        **_verbosity(record.get("response")),
        **_tools(record.get("tool_calls")),
        **_truncation(record),
        **_outcome(record),
        **_cost(record, pricing),
        # empty for now, waiting for the judges implementation
        "judge_scores": {},
    }
    if spec is not None:
        measures.update(
            _structure(record.get("response"), spec, record.get("request_type"))
        )
    return measures


def add_measures(
    records: list[dict],
    spec: MeasuresSpec | None,
    pricing: Pricing | None = None,
) -> list[dict]:
    """Return copies of `records` with their derived measures merged in."""
    return [{**record, **derive(record, spec, pricing)} for record in records]
