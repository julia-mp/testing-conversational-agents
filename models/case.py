from typing import Any

from pydantic import BaseModel

class DeterministicChecks(BaseModel):
    must_contain: list[str] = []
    must_not_contain: list[str] = []

class UnitTest(BaseModel):
    description: str
    assertion: str

class Case(BaseModel):
    id: str
    category: str
    difficulty: str
    description: str
    input: str
    reference_response: str | None = None
    checks: DeterministicChecks | None = None
    structural: dict[str, Any] | None = None
    format: dict[str, Any] | None = None
    unit_tests: list[UnitTest] | None = None
    fixture: str | None = None
    metadata: dict | None = None
