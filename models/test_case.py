from pydantic import BaseModel

class DeterministicChecks(BaseModel):
    must_contain: list[str] = []
    must_not_contain: list[str] = []
    structural: dict | None = None

class TestCase(BaseModel):
    id: str
    category: str
    difficulty: str
    description: str
    input: str
    reference_response: str | None = None
    checks: DeterministicChecks
    metadata: dict | None = None
