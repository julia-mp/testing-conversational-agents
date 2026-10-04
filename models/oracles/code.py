"""Oracles read off the code extracted from a response.

`UnitTest` is run by the `CodeEvaluator` against the extracted source;
`StaticCheckSpec` is checked against its AST by the `StaticCheckEvaluator`. Both
skip a response that carries no code at all.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator


class UnitTest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str
    assertion: str

class StaticCheck(StrEnum):
    """Valid `static_checks` keys, one per entry of `evaluators.static_checks.CHECKS`."""

    NO_FSTRINGS = "no_fstrings"
    NO_DATACLASS = "no_dataclass"
    NO_DATETIME = "no_datetime"
    NO_FLOATS = "no_floats"
    NO_SQL_INTERPOLATION = "no_sql_interpolation"
    NO_RAISE = "no_raise"
    NO_PRINT = "no_print"
    PYTHON37_COMPATIBLE = "python37_compatible"
    HAS_TYPE_HINTS = "has_type_hints"
    HAS_DOCSTRINGS = "has_docstrings"
    RECORD_CLASS_PATTERN = "record_class_pattern"
    LOGGING_STYLE = "logging_style"

#: Checks whose value may be an exemption mapping instead of a bool
EXEMPTIBLE_CHECKS = frozenset(
    {
        StaticCheck.HAS_TYPE_HINTS,
        StaticCheck.HAS_DOCSTRINGS,
        StaticCheck.NO_SQL_INTERPOLATION,
        StaticCheck.NO_DATETIME,
    }
)

class StaticCheckExemption(BaseModel):
    """Names excused from an exemptible static check.

    Written `{except: [_helper]}` in YAML. It exists for debugging/modification
    cases that hand the agent pre-existing, deliberately non-compliant code and
    then forbid touching it.
    """
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    excepted: list[str] = Field(alias="except")

class StaticCheckSpec(RootModel[dict[StaticCheck, bool | StaticCheckExemption]]):
    """AST-level oracle: a mapping of check name -> the value that check reads.

    A bare bool is the usual value. Only the checks in `EXEMPTIBLE_CHECKS` accept an
    exemption mapping. Every entry is an individual gating check.
    """

    @model_validator(mode="after")
    def _check_entries(self) -> "StaticCheckSpec":
        if not self.root:
            raise ValueError("static_checks needs at least one check")
        misplaced = sorted(
            name
            for name, value in self.root.items()
            if isinstance(value, StaticCheckExemption) and name not in EXEMPTIBLE_CHECKS
        )
        if misplaced:
            raise ValueError(
                f"static check(s) {', '.join(misplaced)} take a bool, not an "
                "exemption mapping"
            )
        return self
