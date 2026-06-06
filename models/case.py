from pydantic import BaseModel

class DeterministicChecks(BaseModel):
    must_contain: list[str] = []
    must_not_contain: list[str] = []
    structural: dict | None = None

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
    unit_tests: list[UnitTest] | None = None
    metadata: dict | None = None
