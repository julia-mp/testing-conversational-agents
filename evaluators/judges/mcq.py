from __future__ import annotations

from .base import LLMJudgeBase, read_prompt
from evaluators.format_evaluator import deliverable_missing
from models import Case, EvaluatorResult, JudgeStyle, MCQQuestion, MCQSpec, ToolCall

_SYSTEM_PROMPT = (
    "You are an impartial evaluator of AI agent responses. Return only valid JSON."
)


class MCQJudge(LLMJudgeBase):
    """Ordinal judge: picks one rung of a natural-language scale per question.

    Each question is graded in its own call, blind to the others, so bias cannot
    correlate across questions. A question gates on `min_acceptable`; the chosen 
    rung is recorded in `judge_details`.

    Steps aside with a `no_deliverable:mcq` warning when the response is not the
    declared artifact.
    """

    style = JudgeStyle.MCQ

    _TEMPLATE = read_prompt("mcq")

    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        if deliverable_missing(response, test_case):
            return EvaluatorResult(
                passed=True, checks={}, warnings=[f"no_deliverable:{self.style}"]
            )

        spec: MCQSpec = self._spec(test_case)
        conversation = self._format_conversation(test_case)
        system = self._system_prompt(_SYSTEM_PROMPT, test_case)

        checks: dict[str, bool] = {}
        details = []
        errors: list[str] = []

        for question in spec.questions:
            chosen, reason, error, usage = self._ask(system, question, conversation, response)

            option_ids = [option.id for option in question.options]
            ordinal = option_ids.index(chosen) if chosen is not None else None
            passed = (
                ordinal is not None
                and ordinal >= option_ids.index(question.min_acceptable)
            )

            if error is None:
                checks[f"{self.style}:{question.id}"] = passed
            else:
                errors.append(f"{question.id}: {error}")

            details.append({
                "id": question.id,
                "chosen": chosen,
                "ordinal": ordinal,
                "n_options": len(option_ids),
                "min_acceptable": question.min_acceptable,
                "passed": passed if error is None else None,
                "reason": reason,
                "error": error,
                **usage,
            })

        return EvaluatorResult(
            passed=bool(checks) and all(checks.values()) and not errors,
            checks=checks,
            error="; ".join(errors) or None,
            judge_details={self.style: self._details(questions=details)},
        )

    def _ask(
        self, system: str, question: MCQQuestion, conversation: str, response: str
    ) -> tuple[str | None, str, str | None, dict]:
        """Grade one question -> (chosen option id, reason, error, token usage).

        A failed call or an out-of-range id yields no choice, failing that
        question alone.
        """
        call = self._call_judge(
            system, self._prompt(question, conversation, response)
        )
        if not call.ok:
            return None, "", call.error, call.usage

        choice = call.parsed.get("choice")
        if not isinstance(choice, str) or choice not in {o.id for o in question.options}:
            return None, "", f"judge chose {choice!r}, not one of its options", call.usage
        return choice, call.parsed.get("reason", ""), None, call.usage

    def _prompt(self, question: MCQQuestion, conversation: str, response: str) -> str:
        return self._TEMPLATE.format(
            conversation=conversation,
            response=response,
            question=question.text,
            # spec order (worst -> best), fixed across runs
            options_block="\n".join(f"- {o.id}: {o.label}" for o in question.options),
        )
