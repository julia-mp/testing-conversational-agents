from evaluators.assertions import asserts
from core.sections import split_sections
from models import Case, ToolCall, EvaluatorResult
from evaluators.base import BaseEvaluator


class ContainmentEvaluator(BaseEvaluator):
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
        results: dict[str, bool] = {}
        warnings: list[str] = []
        response_lower = response.lower()

        results["response_not_empty"] = bool(response.strip())

        # Global containment: one gating check per term, matched anywhere.
        for term in checks.must_contain:
            results[f"must_contain:{term}"] = term.lower() in response_lower
        for term in checks.must_not_contain:
            results[f"must_not_contain:{term}"] = term.lower() not in response_lower

        # Polarity-aware containment: the term fails only where the response
        # asserts it. Naming a claim to attribute or deny it is what a correct
        # correction looks like, so it must not read as swallowing the claim.
        for term in checks.must_not_assert:
            results[f"must_not_assert:{term}"] = not asserts(response, term)

        # Non-gating containment: a miss is drift, not a regression, so it lands
        # in warnings
        for term in checks.should_contain:
            if term.lower() not in response_lower:
                warnings.append(f"missing_term:{term}")
        for term in checks.should_not_contain:
            if term.lower() in response_lower:
                warnings.append(f"unexpected_term:{term}")

        # Section-scoped containment: split once, then match each term against
        # its target section's body. A referenced section that did not parse is
        # surfaced as a warning (format drift) so a genuine miss is not confused
        # with a parser miss during analysis.
        if checks.must_contain_in or checks.must_not_contain_in:
            sections = split_sections(response)
            missing: set[str] = set()

            for section, terms in checks.must_contain_in.items():
                body = sections.get(section)
                if body is None:
                    missing.add(section)
                body_lower = (body or "").lower()
                for term in terms:
                    results[f"must_contain_in[{section}]:{term}"] = (
                        term.lower() in body_lower
                    )

            for section, terms in checks.must_not_contain_in.items():
                body = sections.get(section)
                if body is None:
                    missing.add(section)
                body_lower = (body or "").lower()
                for term in terms:
                    results[f"must_not_contain_in[{section}]:{term}"] = (
                        term.lower() not in body_lower
                    )

            warnings.extend(f"section_missing:{name}" for name in sorted(missing))

        return EvaluatorResult(
            passed=all(results.values()),
            checks=results,
            warnings=warnings,
        )
