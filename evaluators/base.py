from abc import ABC, abstractmethod
from models import Case, EvaluatorResult

class BaseEvaluator(ABC):
    @abstractmethod
    def should_run(self, test_case: Case) -> bool:
        ...

    @abstractmethod
    def evaluate(self, response: str, test_case: Case) -> EvaluatorResult:
        ...
