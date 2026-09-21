from core.client import LiteLLMClient

from .base import BaseEvaluator
from .containment_evaluator import ContainmentEvaluator
from .code_evaluator import CodeEvaluator
from .structural import StructuralEvaluator
from .format_evaluator import FormatEvaluator
from .preservation_evaluator import PreservationEvaluator
from .length_evaluator import LengthEvaluator
from .set_recall_evaluator import SetRecallEvaluator
from .tool_call_evaluator import ToolCallEvaluator
from .judges import CheckEvalJudge, MCQJudge, JUDGE_MAX_TOKENS, JUDGE_MODEL

EVALUATORS: list[BaseEvaluator] = [
    ContainmentEvaluator(),
    CodeEvaluator(),
    StructuralEvaluator(),
    FormatEvaluator(),
    PreservationEvaluator(),
    LengthEvaluator(),
    SetRecallEvaluator(),
    ToolCallEvaluator(),
    CheckEvalJudge(
        client=LiteLLMClient(), model=JUDGE_MODEL, max_tokens=JUDGE_MAX_TOKENS
    ),
    MCQJudge(
        client=LiteLLMClient(), model=JUDGE_MODEL, max_tokens=JUDGE_MAX_TOKENS
    ),
]
