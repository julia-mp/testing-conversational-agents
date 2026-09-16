"""The oracle specs a `Case` can carry, one module per evaluator family."""

from .code import (
    EXEMPTIBLE_CHECKS,
    StructuralCheck,
    StructuralExemption,
    StructuralSpec,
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
    ContainmentSpec,
    FormatSpec,
    FormatType,
    LengthBounds,
    LengthSegment,
    LengthSpec,
    SetRecallFact,
    SetRecallSpec,
)
from .tools import RequiredToolCall, ToolCallGroup, ToolCallSpec
