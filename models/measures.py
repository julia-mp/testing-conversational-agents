from pydantic import BaseModel, model_validator


class ResponseShape(BaseModel):
    """One answer format an agent is expected to produce.

    `fields` are required and are what `field_coverage` counts; `conditional`
    fields are legitimately absent in some situations, so their presence is
    recorded but excluded from coverage.
    """

    fields: list[str] = []
    conditional: list[str] = []


class MeasuresSpec(BaseModel):
    """What to measure about an agent's response shape.

    Declared per agent (`agents/<agent>/measures.yaml`), and only agents
    whose responses are structured have one. `enums` names fields whose body
    is a value from a fixed set, and applies whichever shape is in force.

    Two forms, and an agent uses one or the other:

    * flat - a single `fields`/`conditional` pair, for an agent whose answers
      always take the same shape.
    * shaped - `shapes` declares several named formats and `by_request_type`
      says which one each request type calls for.
    """

    fields: list[str] = []
    conditional: list[str] = []
    enums: dict[str, list[str]] = {}
    shapes: dict[str, ResponseShape] = {}
    by_request_type: dict[str, str] = {}

    @model_validator(mode="after")
    def _check_shapes(self) -> "MeasuresSpec":
        if self.shapes and (self.fields or self.conditional):
            raise ValueError(
                "a measures spec is flat or shaped, not both: move top-level "
                "fields/conditional into a shape"
            )
        if self.by_request_type and not self.shapes:
            raise ValueError("by_request_type needs shapes to map onto")
        unknown = sorted(set(self.by_request_type.values()) - set(self.shapes))
        if unknown:
            raise ValueError(
                f"by_request_type names undeclared shape(s): {', '.join(unknown)}"
            )
        return self

    @property
    def shaped(self) -> bool:
        return bool(self.shapes)

    @property
    def field_vocabulary(self) -> set[str]:
        """Every field name this agent's answers can carry, across all shapes."""
        names = set(self.fields) | set(self.conditional)
        for shape in self.shapes.values():
            names |= set(shape.fields) | set(shape.conditional)
        return names

    def shape_for(self, request_type: str | None) -> tuple[str | None, ResponseShape] | None:
        """The (name, shape) this request type calls for, or None if it has no declared shape.
        """
        if not self.shaped:
            if not self.fields and not self.conditional:
                return None
            return None, ResponseShape(fields=self.fields, conditional=self.conditional)
        name = self.by_request_type.get(request_type or "")
        if name is None:
            return None
        return name, self.shapes[name]
