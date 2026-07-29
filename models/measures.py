from pydantic import BaseModel


class MeasuresSpec(BaseModel):
    """What to measure about an agent's response shape.

    Declared per agent (`agents/<agent>/measures.yaml`), and only agents
    whose responses are structured have one.

    `fields` are expected in every response and are what `field_coverage`
    counts. `conditional` fields are legitimately absent in some situations,
    so their presence is recorded but excluded from coverage. `enums` names
    fields whose body is a value from a fixed set.
    """

    fields: list[str] = []
    conditional: list[str] = []
    enums: dict[str, list[str]] = {}
