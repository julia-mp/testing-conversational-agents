from functools import lru_cache

from core.loaders import load_measures_spec
from core.sections import find_enum_value, split_sections
from evaluators.assertions import asserts, contains
from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, ToolCall
from models.oracles.text import AnyOfTerms


@lru_cache(maxsize=None)
def _field_vocabulary(agent: str | None) -> set[str] | None:
    """The agent's declared section names, or None to parse permissively."""
    spec = load_measures_spec(agent) if agent else None
    return spec.field_vocabulary if spec else None


@lru_cache(maxsize=None)
def _enum_fields(agent: str | None) -> dict[str, tuple[str, ...]]:
    """The agent's enum fields and their allowed values (see `MeasuresSpec.enums`)."""
    spec = load_measures_spec(agent) if agent else None
    return {field: tuple(values) for field, values in (spec.enums if spec else {}).items()}


def _field_states(body: str | None, term: str, allowed: tuple[str, ...] | None) -> bool:
    """True if a field body carries `term`. In an enum field a term that is one of its values
    must be the value the field states, not a substring of it.
    """
    if allowed and term.lower() in allowed:
        return find_enum_value(body or "", list(allowed)) == term.lower()
    return contains(body or "", term)


class TextRuleEvaluator(BaseEvaluator):
    """Substring oracle over the response text; see `TextRuleSpec`."""

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.text_rules)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        checks = test_case.text_rules
        response = response or ""
        results: dict[str, bool] = {"response_not_empty": bool(response.strip())}
        warnings: list[str] = []

        # Global containment: one gating check per term, matched anywhere.
        for term in checks.must_contain:
            results[f"must_contain:{term}"] = contains(response, term)
        for term in checks.must_not_contain:
            results[f"must_not_contain:{term}"] = not contains(response, term)

        # the term fails only where the response asserts it
        for term in checks.must_not_assert:
            results[f"must_not_assert:{term}"] = not asserts(response, term)

        for term in checks.should_contain:
            if not contains(response, term):
                warnings.append(f"missing_term:{term}")
        for term in checks.should_not_contain:
            if contains(response, term):
                warnings.append(f"unexpected_term:{term}")

        if checks.must_contain_in or checks.must_not_contain_in:
            sections = split_sections(response, _field_vocabulary(test_case.agent))
            enums = _enum_fields(test_case.agent)
            missing: set[str] = set()

            for label, scoped, expected in (
                ("must_contain_in", checks.must_contain_in, True),
                ("must_not_contain_in", checks.must_not_contain_in, False),
            ):
                for section, terms in scoped.items():
                    body = sections.get(section)
                    allowed = enums.get(section)
                    if body is None:
                        missing.add(section)
                    for term in terms:
                        if isinstance(term, AnyOfTerms):
                            name, found = term.label, any(
                                _field_states(body, alt, allowed) for alt in term.any_of
                            )
                        else:
                            name, found = term, _field_states(body, term, allowed)
                        results[f"{label}[{section}]:{name}"] = found is expected

            warnings.extend(f"section_missing:{name}" for name in sorted(missing))

        return EvaluatorResult(
            passed=all(results.values()),
            checks=results,
            warnings=warnings,
        )
