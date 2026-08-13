from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

class DeterministicChecks(BaseModel):
    """Substring oracle over the response text.

    `must_contain`/`must_not_contain` match anywhere; the `*_in` variants scope a
    term to a named output section (the evaluator splits the response on generic
    `label:` headers, so section names come from the case). `must_not_assert` is
    the polarity-aware form: it fails only where the response states the term in
    its own voice, not where it quotes it to reject it. Every `must_*` term is an
    individual gating check; the `should_*` counterparts emit warnings instead.
    """
    must_contain: list[str] = []
    must_not_contain: list[str] = []
    must_not_assert: list[str] = []
    must_contain_in: dict[str, list[str]] = {}
    must_not_contain_in: dict[str, list[str]] = {}
    should_contain: list[str] = []
    should_not_contain: list[str] = []

class ConversationTurn(BaseModel):
    """One scripted prior turn of a multi-turn case.

    The context is fixed so the reply to `input` is the only generated turn.
    """
    role: Literal["user", "assistant"]
    content: str

class UnitTest(BaseModel):
    description: str
    assertion: str

class RequiredToolCall(BaseModel):
    """One tool call the agent MUST make for the task to count as completed.

    `args` checks only the keys listed; each value is a scalar (exact,
    case-insensitive) or `{any_of: [...]}` (passes if any candidate is a
    case-insensitive substring). `result_not_empty` also requires the call to
    have returned something.
    """
    tool: str
    args: dict[str, Any] = {}
    result_not_empty: bool = False

class ForbiddenToolCall(BaseModel):
    """A tool call the agent MUST NOT make; a match is a hard failure.

    Omitting `args` forbids any call to `tool`; giving it forbids only calls whose
    arguments match (same rules as `RequiredToolCall.args`).
    """
    tool: str
    args: dict[str, Any] | None = None

class SetRecallFact(BaseModel):
    """One essential fact the response must recall.

    Recalled when ANY entry in `any_of` appears as a case-insensitive substring:
    the alternatives are surface forms of one fact, not separate requirements.
    """
    name: str
    any_of: list[str]

class SetRecallSpec(BaseModel):
    """Declarative recall oracle over a set of essential facts.

    At the default `min_recall: 1.0` every fact gates individually. Lower, and
    the gate is aggregate recall (hits/total >= min_recall) with individual
    misses surfaced as warnings (behavioral drift).
    """
    facts: list[SetRecallFact] = []
    min_recall: float = 1.0

class ToolCallGroup(BaseModel):
    """A disjunctive (OR / threshold) tool-use requirement.

    Satisfied when at least `min_required` of `any_of` are each matched by a
    DISTINCT actual call — an OR across *different tools*, which
    `RequiredToolCall.args`'s `any_of` (an OR within one arg of one tool) cannot
    express. `name` labels the group's check; give distinct names when two groups
    share the same tools.
    """
    any_of: list[RequiredToolCall]
    min_required: int = 1
    name: str | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> "ToolCallGroup":
        if not self.any_of:
            raise ValueError("one_of group needs at least one alternative")
        if not (1 <= self.min_required <= len(self.any_of)):
            raise ValueError(
                f"min_required={self.min_required} out of range 1..{len(self.any_of)}"
            )
        return self

class ToolCallSpec(BaseModel):
    """Declarative oracle for an agent's tool use (order-independent).

    Each `required` entry must be satisfied by a distinct actual call; `one_of`
    groups are scored independently of `required` and of each other. Unmatched
    requirements fail, leftover actual calls are warnings (behavioral drift), and
    `must_not_call` matches fail outright.
    """
    required: list[RequiredToolCall] = []
    one_of: list[ToolCallGroup] = []
    must_not_call: list[ForbiddenToolCall] = []

def _reject_duplicate_ids(ids: list[str], label: str) -> None:
    """Raise if any id repeats.

    Ids name the checks a judge emits, so a duplicate would silently overwrite a
    sibling's verdict.
    """
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate {label} id(s): {', '.join(duplicates)}")

class JudgeCriterion(BaseModel):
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

    must: list[JudgeCriterion] = []
    should: list[JudgeCriterion] = []

    @model_validator(mode="after")
    def _check_criteria(self) -> "CheckEvalSpec":
        criteria = self.must + self.should
        if not criteria:
            raise ValueError("checkeval needs at least one criterion")
        # one namespace across both lists: they share the result's check keys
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
    passes when the chosen option sits at or after `min_acceptable`. Point
    `min_acceptable` at the first option to make a question drift-only — it can
    then never fail, and only its position is read.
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
    """Questions for the MCQ judge (see `MCQQuestion` for the scale semantics)."""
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

    Field names ARE the judge styles: each `LLMJudgeBase` subclass reads the field
    matching its `style` and writes back under that key in `judge_details`. The
    set is closed (`extra="forbid"`) so a rubric under a misspelled key fails
    loudly instead of silently dropping a judge from the run. A case carries the
    rubric only; judge model and template stay pinned in code.
    """
    model_config = ConfigDict(extra="forbid")

    checkeval: CheckEvalSpec | None = None
    mcq: MCQSpec | None = None

    @model_validator(mode="after")
    def _check_any_style(self) -> "LLMJudgeSpec":
        if self.checkeval is None and self.mcq is None:
            raise ValueError("llm_judges must configure at least one judge style")
        return self

class Case(BaseModel):
    id: str
    agent: str | None = None
    category: str
    difficulty: str
    description: str
    conversation: list[ConversationTurn] = []
    input: str
    reference_response: str | None = None
    checks: DeterministicChecks | None = None
    structural: dict[str, Any] | None = None
    format: dict[str, Any] | None = None
    length: dict[str, Any] | None = None
    set_recall: SetRecallSpec | None = None
    unit_tests: list[UnitTest] | None = None
    tool_calls: ToolCallSpec | None = None
    llm_judges: LLMJudgeSpec | None = None
    fixture: str | None = None
    code_context: str | None = None
    metadata: dict | None = None
