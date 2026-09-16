from functools import lru_cache

from core.loaders import load_measures_spec
from core.sections import split_sections
from evaluators.assertions import asserts
from evaluators.base import BaseEvaluator
from models import Case, EvaluatorResult, ToolCall


@lru_cache(maxsize=None)
def _field_vocabulary(agent: str | None) -> set[str] | None:
    """The agent's declared section names, or None to parse permissively."""
    spec = load_measures_spec(agent) if agent else None
    return spec.field_vocabulary if spec else None


class ContainmentEvaluator(BaseEvaluator):
    """Substring oracle over the response text; see `ContainmentSpec`."""

    def should_run(self, test_case: Case) -> bool:
        return bool(test_case.checks)

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        checks = test_case.checks
        response = response or ""
        response_lower = response.lower()
        results: dict[str, bool] = {"response_not_empty": bool(response.strip())}
        warnings: list[str] = []

        # Global containment: one gating check per term, matched anywhere.
        for term in checks.must_contain:
            results[f"must_contain:{term}"] = term.lower() in response_lower
        for term in checks.must_not_contain:
            results[f"must_not_contain:{term}"] = term.lower() not in response_lower

        # the term fails only where the response asserts it
        for term in checks.must_not_assert:
            results[f"must_not_assert:{term}"] = not asserts(response, term)

        for term in checks.should_contain:
            if term.lower() not in response_lower:
                warnings.append(f"missing_term:{term}")
        for term in checks.should_not_contain:
            if term.lower() in response_lower:
                warnings.append(f"unexpected_term:{term}")

        if checks.must_contain_in or checks.must_not_contain_in:
            sections = split_sections(response, _field_vocabulary(test_case.agent))
            missing: set[str] = set()

            for label, scoped, expected in (
                ("must_contain_in", checks.must_contain_in, True),
                ("must_not_contain_in", checks.must_not_contain_in, False),
            ):
                for section, terms in scoped.items():
                    body = sections.get(section)
                    if body is None:
                        missing.add(section)
                    body_lower = (body or "").lower()
                    for term in terms:
                        results[f"{label}[{section}]:{term}"] = (
                            term.lower() in body_lower
                        ) is expected

            warnings.extend(f"section_missing:{name}" for name in sorted(missing))

        return EvaluatorResult(
            passed=all(results.values()),
            checks=results,
            warnings=warnings,
        )
