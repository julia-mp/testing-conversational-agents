from .base import BaseEvaluator
from .containment_evaluator import ContainmentEvaluator
from .code_evaluator import CodeEvaluator
from .structural_evaluator import StructuralEvaluator
from .format_evaluator import FormatEvaluator
from .length_evaluator import LengthEvaluator
from .set_recall_evaluator import SetRecallEvaluator
from .tool_call_evaluator import ToolCallEvaluator

EVALUATORS: list[BaseEvaluator] = [
    ContainmentEvaluator(),
    CodeEvaluator(),
    StructuralEvaluator(),
    FormatEvaluator(),
    LengthEvaluator(),
    SetRecallEvaluator(),
    ToolCallEvaluator(),
]
