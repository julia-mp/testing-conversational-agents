from __future__ import annotations

from evaluators.judges.base import LLMJudgeBase, read_prompt
from models import Case, EvaluatorResult, MCQQuestion, MCQSpec, ToolCall

_SYSTEM_PROMPT = (
    "You are an impartial evaluator of AI agent responses. Return only valid JSON."
)


class MCQJudge(LLMJudgeBase):
    """Ordinal judge: picks one rung of a natural-language scale per question.

    Each question is graded in its own call, blind to the others, so bias cannot
    correlate across questions. A question gates on `min_acceptable` and nothing
    else; the chosen rung is recorded in `judge_details` without being judged,
    since drift shows up in the cross-version rung distribution, not in one run.
    """

    style = "mcq"
    template_version = "mcq-v1"

    _TEMPLATE = read_prompt("mcq")

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        spec: MCQSpec = self._spec(test_case)
        conversation = self._format_conversation(test_case)

        checks: dict[str, bool] = {}
        details = []
        any_call_failed = False

        for question in spec.questions:
            chosen, reason, error = self._ask(question, conversation, response)
            any_call_failed = any_call_failed or error is not None

            option_ids = [o.id for o in question.options]
            ordinal = option_ids.index(chosen) if chosen is not None else None
            passed = (
                ordinal is not None
                and ordinal >= option_ids.index(question.min_acceptable)
            )

            checks[f"{self.style}:{question.id}"] = passed
            details.append({
                "id": question.id,
                "chosen": chosen,
                "ordinal": ordinal,
                "n_options": len(option_ids),
                "min_acceptable": question.min_acceptable,
                "passed": passed,
                "reason": reason,
                "error": error,
            })

        # Mirrors CheckEval's gate key so a failed call stays distinguishable
        # from a genuine low rung.
        if any_call_failed:
            checks[f"{self.style}_judge_ok"] = False

        return EvaluatorResult(
            passed=all(checks.values()),
            checks=checks,
            judge_details={self.style: self._details(questions=details)},
        )

    def _ask(
        self, question: MCQQuestion, conversation: str, response: str
    ) -> tuple[str | None, str, str | None]:
        """Grade one question -> (chosen option id, reason, error).

        A failed call or an out-of-range id yields no choice, failing that
        question alone.
        """
        call = self._call_judge(
            _SYSTEM_PROMPT, self._prompt(question, conversation, response)
        )
        if not call.ok:
            return None, "", call.error

        choice = call.parsed.get("choice")
        if not isinstance(choice, str) or choice not in {o.id for o in question.options}:
            return None, "", f"judge chose {choice!r}, not one of its options"
        return choice, call.parsed.get("reason", ""), None

    def _prompt(self, question: MCQQuestion, conversation: str, response: str) -> str:
        return self._TEMPLATE.format(
            conversation=conversation,
            response=response,
            question=question.text,
            # spec order (worst -> best), fixed across runs
            options_block="\n".join(f"- {o.id}: {o.label}" for o in question.options),
        )
