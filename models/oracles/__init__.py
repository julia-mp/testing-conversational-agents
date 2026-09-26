"""The oracle specs a `Case` can carry, one module per evaluator family."""

from .code import (
    EXEMPTIBLE_CHECKS,
    StaticCheck,
    StaticCheckExemption,
    StaticCheckSpec,
    UnitTest,
)
from .judges import (
    CheckEvalSpec,
    CheckEvalCriterion,
    JudgeCatalog,
    JudgeStyle,
    LLMJudgeSpec,
    MCQOption,
    MCQQuestion,
    MCQSpec,
)
from .text import (
    TextRuleSpec,
    FormatSpec,
    FormatType,
    LengthBounds,
    LengthSegment,
    LengthSpec,
    RequiredFact,
    RequiredFactsSpec,
)
from .tools import RequiredToolCall, ToolCallGroup, ExpectedToolCallsSpec
