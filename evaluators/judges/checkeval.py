from __future__ import annotations

from evaluators.judges.base import JudgeCall, LLMJudgeBase, read_prompt
from models import Case, CheckEvalSpec, EvaluatorResult, JudgeCriterion, ToolCall

_SYSTEM_PROMPT = (
    "You are an impartial evaluator of AI agent responses. Return only valid JSON."
)


class CheckEvalJudge(LLMJudgeBase):
    """CheckEval-style judge: one true/false verdict per natural-language criterion.

    `must` criteria become gating checks and `should` criteria become warnings,
    but the judge sees one flat list and is not told which is which. Verdicts are
    matched by criterion id, not position; an unanswered `must` criterion fails.
    """

    style = "checkeval"
    template_version = "checkeval-v1"

    _TEMPLATE = read_prompt("checkeval")

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec: CheckEvalSpec = self._spec(test_case)
        criteria = spec.must + spec.should

        call = self._call_judge(
            _SYSTEM_PROMPT,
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
        warnings: list[str] = []
        details = []
        for criterion in criteria:
            gating = criterion.id in gating_ids
            verdict = verdicts.get(criterion.id)
            # A missing verdict is not a pass: fail it if gating, warn otherwise.
            passed = bool(verdict.get("passed")) if verdict else False
            reason = verdict.get("reason", "") if verdict else "not answered by judge"

            if gating:
                checks[f"{self.style}:{criterion.id}"] = passed
            elif not passed:
                warnings.append(f"{self.style}:{criterion.id}: {reason}")

            details.append({
                "id": criterion.id,
                "gating": gating,
                "passed": passed,
                "reason": reason,
                "answered": verdict is not None,
            })

        return EvaluatorResult(
            passed=all(checks.values()),
            checks=checks,
            warnings=warnings,
            judge_details={self.style: self._details(criteria=details)},
        )

    @staticmethod
    def _criteria_block(criteria: list[JudgeCriterion]) -> str:
        return "\n".join(f"- {c.id}: {c.text}" for c in criteria)
