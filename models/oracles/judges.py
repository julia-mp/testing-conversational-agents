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

def _entry_id(entry) -> str:
    """The id of a rubric entry, whether it is written out or named."""
    return entry if isinstance(entry, str) else entry.id

def _reject_duplicate_ids(ids: list[str], label: str) -> None:
    """Raise if any id repeats."""
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate {label} id(s): {', '.join(duplicates)}")

class CheckEvalCriterion(BaseModel):
    """One natural-language criterion a CheckEval-style judge answers true/false."""
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    applies_without_deliverable: bool = False

class CheckEvalSpec(BaseModel):
    """Criteria for the CheckEval-style boolean judge, split by what a miss means.

    Every `must` criterion gates individually. A missed `should` is a warning and the run
    still counts as functionally passing.
    """
    model_config = ConfigDict(extra="forbid")

    must: list[CheckEvalCriterion | str] = []
    should: list[CheckEvalCriterion | str] = []

    @model_validator(mode="after")
    def _check_criteria(self) -> "CheckEvalSpec":
        criteria = self.must + self.should
        if not criteria:
            raise ValueError("checkeval needs at least one criterion")
        _reject_duplicate_ids([_entry_id(c) for c in criteria], "criterion")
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

    `options` is ordered worst -> best and the question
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

    questions: list[MCQQuestion | str] = []

    @model_validator(mode="after")
    def _check_questions(self) -> "MCQSpec":
        if not self.questions:
            raise ValueError("mcq needs at least one question")
        _reject_duplicate_ids([_entry_id(q) for q in self.questions], "question")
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

    def resolved(self, catalog: "JudgeCatalog | None") -> "LLMJudgeSpec":
        """This spec with every named entry replaced by its catalog definition."""
        names = [
            _entry_id(e)
            for e in (self.checkeval.must + self.checkeval.should if self.checkeval else [])
            + (self.mcq.questions if self.mcq else [])
            if isinstance(e, str)
        ]
        if not names:
            return self
        if catalog is None:
            raise ValueError(
                f"names judge criteria the agent has no judges.yaml to define: "
                f"{', '.join(names)}"
            )

        def expand(style: JudgeStyle, entries: list) -> list:
            return [catalog.lookup(style, e) if isinstance(e, str) else e for e in entries]

        return self.model_copy(update={
            "checkeval": self.checkeval.model_copy(update={
                "must": expand(JudgeStyle.CHECKEVAL, self.checkeval.must),
                "should": expand(JudgeStyle.CHECKEVAL, self.checkeval.should),
            }) if self.checkeval else None,
            "mcq": self.mcq.model_copy(update={
                "questions": expand(JudgeStyle.MCQ, self.mcq.questions),
            }) if self.mcq else None,
        })


class JudgeCatalog(BaseModel):
    """The named criteria an agent's cases can draw on (`agents/<agent>/judges.yaml`)."""
    model_config = ConfigDict(extra="forbid")

    agent_description: str | None = None
    checkeval: list[CheckEvalCriterion] = []
    mcq: list[MCQQuestion] = []

    @model_validator(mode="after")
    def _check_catalog(self) -> "JudgeCatalog":
        if not self.checkeval and not self.mcq:
            raise ValueError("judges.yaml must define at least one criterion")
        ids = [c.id for c in self.checkeval] + [q.id for q in self.mcq]
        _reject_duplicate_ids(ids, "catalog criterion")
        return self

    def lookup(self, style: JudgeStyle, name: str) -> CheckEvalCriterion | MCQQuestion:
        """The catalog entry `name` refers to, for the judge whose list it sits in."""
        for entry in getattr(self, style.value):
            if entry.id == name:
                return entry
        raise ValueError(f"no {style.value} criterion named '{name}' in judges.yaml")


assert {s.value for s in JudgeStyle} == set(LLMJudgeSpec.model_fields), (
    "JudgeStyle and LLMJudgeSpec fields have drifted apart"
)
