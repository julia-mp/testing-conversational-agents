from __future__ import annotations

from .caller import JudgeCall
from .base import LLMJudgeBase, read_prompt
from evaluators.format_evaluator import deliverable_missing
from models import Case, CheckEvalSpec, EvaluatorResult, CheckEvalCriterion, JudgeStyle, ToolCall

_SYSTEM_PROMPT = (
    "You are an impartial evaluator of AI agent responses. Return only valid JSON."
)


def asked_criteria(spec: CheckEvalSpec, response: str, test_case: Case) -> list[CheckEvalCriterion]:
    """The criteria this response is asked about.
    A response that is not the declared artifact is asked only the criteria marked
    `applies_without_deliverable`.
    """
    criteria = spec.must + spec.should
    if deliverable_missing(response, test_case):
        return [c for c in criteria if c.applies_without_deliverable]
    return criteria


class CheckEvalJudge(LLMJudgeBase):
    """CheckEval-style judge: one true/false verdict per natural-language criterion.

    `must` criteria become gating checks and `should` criteria become warnings,
    but the judge sees one flat list and is not told which is which. Verdicts are
    matched by criterion id.

    On a response that is not the declared artifact it asks only the criteria that
    still apply (see `asked_criteria`) and adds a `no_deliverable:checkeval` warning.
    """

    style = JudgeStyle.CHECKEVAL

    _TEMPLATE = read_prompt("checkeval")

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec: CheckEvalSpec = self._spec(test_case)
        criteria = asked_criteria(spec, response, test_case)
        warnings: list[str] = []
        if len(criteria) < len(spec.must) + len(spec.should):
            warnings.append(f"no_deliverable:{self.style}")
        if not criteria:
            return EvaluatorResult(passed=True, checks={}, warnings=warnings)

        call = self._call_judge(
            self._system_prompt(_SYSTEM_PROMPT, test_case),
            self._TEMPLATE.format(
                conversation=self._format_conversation(test_case),
                response=response,
                criteria_block=self._criteria_block(criteria),
            ),
        )
        if not call.ok:
            return self._error_result(call)

        raw_items = call.parsed.get("criteria")
        if not isinstance(raw_items, list):
            return self._error_result(
                JudgeCall(parsed=None, raw=call.raw, error="judge JSON had no 'criteria' list")
            )

        verdicts = {
            item["id"]: item
            for item in raw_items
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }

        gating_ids = {c.id for c in spec.must}
        checks: dict[str, bool] = {}
        details = []
        unanswered: list[str] = []
        for criterion in criteria:
            gating = criterion.id in gating_ids
            verdict = verdicts.get(criterion.id)
            details.append({
                "id": criterion.id,
                "gating": gating,
                "passed": bool(verdict.get("passed")) if verdict else None,
                "reason": verdict.get("reason", "") if verdict else "not answered by judge",
                "answered": verdict is not None,
            })
            # A criterion the judge skipped has no verdict, so it is neither a
            # failed check nor a warning: it leaves the evaluator unscored.
            if verdict is None:
                unanswered.append(criterion.id)
            elif gating:
                checks[f"{self.style}:{criterion.id}"] = details[-1]["passed"]
            elif not details[-1]["passed"]:
                warnings.append(f"{self.style}:{criterion.id}")

        return EvaluatorResult(
            passed=all(checks.values()) and not unanswered,
            checks=checks,
            warnings=warnings,
            error=f"judge did not answer: {', '.join(unanswered)}" if unanswered else None,
            judge_details={self.style: self._details(criteria=details, **call.usage)},
        )

    @staticmethod
    def _criteria_block(criteria: list[CheckEvalCriterion]) -> str:
        return "\n".join(f"- {c.id}: {c.text}" for c in criteria)
