"""The rubrics a case hands to the LLM judges.

A case carries the rubric only; the judge model and the prompt template stay
pinned in code, so a case cannot silently change what a judge is.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator


class JudgeStyle(StrEnum):
    """Valid `LLMJudgeBase.style` values, one per `LLMJudgeSpec` field."""

    CHECKEVAL = "checkeval"
    MCQ = "mcq"

def _reject_duplicate_ids(ids: list[str], label: str) -> None:
    """Raise if any id repeats.

    Ids name the checks a judge emits, so a duplicate would silently overwrite a
    sibling's verdict.
    """
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate {label} id(s): {', '.join(duplicates)}")

class CheckEvalCriterion(BaseModel):
    """One natural-language criterion a CheckEval-style judge answers true/false.

    `id` reaches the result as the check key, so rewording `text` leaves the
    cross-version comparison intact; renaming the id declares a new criterion.
    """
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str

class CheckEvalSpec(BaseModel):
    """Criteria for the CheckEval-style boolean judge, split by what a miss means.

    Every `must` criterion gates individually: a false verdict is a functional
    regression. A missed `should` is a warning (behavioral drift) and the run
    still counts as functionally passing.
    """
    model_config = ConfigDict(extra="forbid")

    must: list[CheckEvalCriterion] = []
    should: list[CheckEvalCriterion] = []

    @model_validator(mode="after")
    def _check_criteria(self) -> "CheckEvalSpec":
        criteria = self.must + self.should
        if not criteria:
            raise ValueError("checkeval needs at least one criterion")
        _reject_duplicate_ids([c.id for c in criteria], "criterion")
        return self

class MCQOption(BaseModel):
    """One rung of an MCQ judge's natural-language scale.
    The judge answers with `id`; `label` carries the meaning of the rung.
    """
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str

class MCQQuestion(BaseModel):
    """One ordinal question the MCQ judge answers by picking an option id.

    `options` is ordered worst -> best, and that order IS the scale: the question
    passes when the chosen option sits at or after `min_acceptable`.
    """
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    options: list[MCQOption]
    min_acceptable: str

    @model_validator(mode="after")
    def _check_options(self) -> "MCQQuestion":
        if len(self.options) < 2:
            raise ValueError(f"question '{self.id}' needs at least two options")
        option_ids = [o.id for o in self.options]
        _reject_duplicate_ids(option_ids, f"option (question '{self.id}')")
        if self.min_acceptable not in option_ids:
            raise ValueError(
                f"question '{self.id}': min_acceptable '{self.min_acceptable}' is not "
                f"one of its options ({', '.join(option_ids)})"
            )
        return self

class MCQSpec(BaseModel):
    """Questions for the MCQ judge."""
    model_config = ConfigDict(extra="forbid")

    questions: list[MCQQuestion] = []

    @model_validator(mode="after")
    def _check_questions(self) -> "MCQSpec":
        if not self.questions:
            raise ValueError("mcq needs at least one question")
        _reject_duplicate_ids([q.id for q in self.questions], "question")
        return self

class LLMJudgeSpec(BaseModel):
    """The judge rubrics a case carries, one field per judge style.

    The set is closed (`extra="forbid"`) so a rubric under a misspelled key fails
    loudly instead of silently dropping a judge from the run.
    """
    model_config = ConfigDict(extra="forbid")

    checkeval: CheckEvalSpec | None = None
    mcq: MCQSpec | None = None

    @model_validator(mode="after")
    def _check_any_style(self) -> "LLMJudgeSpec":
        if self.checkeval is None and self.mcq is None:
            raise ValueError("llm_judges must configure at least one judge style")
        return self


assert {s.value for s in JudgeStyle} == set(LLMJudgeSpec.model_fields), (
    "JudgeStyle and LLMJudgeSpec fields have drifted apart"
)
