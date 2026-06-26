from abc import ABC, abstractmethod
from models import Case, EvaluatorResult, ToolCall

class BaseEvaluator(ABC):
    @abstractmethod
    def should_run(self, test_case: Case) -> bool:
        ...

    @abstractmethod
    def evaluate(
        self,
        response: str,
        test_case: Case,
        tool_calls: list[ToolCall] | None = None,
    ) -> EvaluatorResult:
        ...
