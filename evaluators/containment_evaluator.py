import re

from models import Case, ToolCall, EvaluatorResult
from evaluators.base import BaseEvaluator

_HEADER_RE = re.compile(
    r"^[ \t]*[#>*]*[ \t]*([A-Za-z][A-Za-z0-9 _\-]{0,30}?)[ \t]*:(?=[ \t]|$)(.*)$"
)


def _normalize_label(label: str) -> str:
    """Fold a header label to the snake_case key used in the case (case-,
    space- and hyphen-insensitive), e.g. `Root Cause` / `root-cause` ->
    `root_cause`."""
    return re.sub(r"[ \-]+", "_", label.strip().lower())


def _split_sections(response: str) -> dict[str, str]:
    """Split a response into {normalized_label: body} on `label:` headers.

    A section's body runs from its header (including any inline text after the
    colon) up to the next header or end of text. Text before the first header is
    dropped - only labeled sections are addressable. Repeated headers merge.
    """
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in response.splitlines():
        match = _HEADER_RE.match(line)
        if match:
            current = _normalize_label(match.group(1))
            sections.setdefault(current, [])
            inline = match.group(2)
            if inline.strip():
                sections[current].append(inline)
        elif current is not None:
            sections[current].append(line)
    return {name: "\n".join(body) for name, body in sections.items()}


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

        # Section-scoped containment: split once, then match each term against
        # its target section's body. A referenced section that did not parse is
        # surfaced as a warning (format drift) so a genuine miss is not confused
        # with a parser miss during analysis.
        if checks.must_contain_in or checks.must_not_contain_in:
            sections = _split_sections(response)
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
