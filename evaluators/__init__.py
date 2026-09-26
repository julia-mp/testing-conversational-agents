from core.client import LiteLLMClient

from .base import BaseEvaluator
from .text_rule_evaluator import TextRuleEvaluator
from .code_evaluator import CodeEvaluator
from .static_checks import StaticCheckEvaluator
from .format_evaluator import FormatEvaluator
from .preservation_evaluator import PreservationEvaluator
from .length_evaluator import LengthEvaluator
from .required_facts_evaluator import RequiredFactsEvaluator
from .tool_call_evaluator import ToolCallEvaluator
from .judges import CheckEvalJudge, MCQJudge, JUDGE_MAX_TOKENS, JUDGE_MODEL

EVALUATORS: list[BaseEvaluator] = [
    TextRuleEvaluator(),
    CodeEvaluator(),
    StaticCheckEvaluator(),
    FormatEvaluator(),
    PreservationEvaluator(),
    LengthEvaluator(),
    RequiredFactsEvaluator(),
    ToolCallEvaluator(),
    CheckEvalJudge(
        client=LiteLLMClient(), model=JUDGE_MODEL, max_tokens=JUDGE_MAX_TOKENS
    ),
    MCQJudge(
        client=LiteLLMClient(), model=JUDGE_MODEL, max_tokens=JUDGE_MAX_TOKENS
    ),
]
