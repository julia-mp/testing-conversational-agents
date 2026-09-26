"""The test case itself: the task, its context, and the oracles that judge it.

Every oracle field is optional and each one is what selects an evaluator - an
evaluator runs when the field it reads is present (`should_run`), so this field
list is the framework's oracle inventory. The specs themselves live in
`models.oracles`, one module per evaluator family.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from models.oracles import (
    TextRuleSpec,
    FormatSpec,
    LLMJudgeSpec,
    LengthSpec,
    RequiredFactsSpec,
    StaticCheckSpec,
    ExpectedToolCallsSpec,
    UnitTest,
)


class ConversationTurn(BaseModel):
    """One scripted prior turn of a multi-turn case.

    The context is fixed so the reply to `input` is the only generated turn.
    """

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str


class Case(BaseModel):
    """A case seeds at most one world, and the two forms are not interchangeable:
    `fixture_sql` is inline DDL the code evaluator executes into a throwaway
    SQLite database before running `unit_tests`, while `fixture_file` names a
    world file under the agent's `cases/fixtures/` that a tool-using agent loads
    to answer its tool calls.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    agent: str | None = None
    category: str
    difficulty: str
    description: str
    conversation: list[ConversationTurn] = []
    input: str
    reference_response: str | None = None
    text_rules: TextRuleSpec | None = None
    static_checks: StaticCheckSpec | None = None
    format: FormatSpec | None = None
    length: LengthSpec | None = None
    required_facts: RequiredFactsSpec | None = None
    unit_tests: list[UnitTest] | None = None
    expected_tool_calls: ExpectedToolCallsSpec | None = None
    llm_judges: LLMJudgeSpec | None = None
    fixture_sql: str | None = None
    fixture_file: str | None = None
    code_context: str | None = None
    # code agent specific, top-level names to preserve
    preserve: list[str] = []
    metadata: dict | None = None

    @model_validator(mode="after")
    def _check_fixture(self) -> "Case":
        if self.fixture_sql is not None and self.fixture_file is not None:
            raise ValueError(
                "a case seeds one world: give fixture_sql or fixture_file, not both"
            )
        if self.preserve and not self.code_context and not any(
            turn.role == "assistant" for turn in self.conversation
        ) and "\n    " not in self.input:
            raise ValueError(
                "preserve needs an original to compare against: code_context, a "
                "scripted assistant turn, or a code block in the input"
            )
        return self
