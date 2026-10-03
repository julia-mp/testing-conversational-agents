"""Oracles read directly off the response text.

Each spec is the declarative half of one evaluator: `TextRuleSpec` ->
`TextRuleEvaluator`, `RequiredFactsSpec` -> `RequiredFactsEvaluator`, and so on. A
case carries the spec; how it is checked stays in the evaluator.
"""

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator


class AnyOfTerms(BaseModel):
    """Surface forms of one fact: matched when ANY entry appears. The
    alternatives are spellings of the same thing, not separate requirements."""

    model_config = ConfigDict(extra="forbid")

    any_of: list[str] = Field(min_length=1)

    @property
    def label(self) -> str:
        return "|".join(self.any_of)

class TextRuleSpec(BaseModel):
    """Substring oracle over the response text.

    `must_contain`/`must_not_contain` match anywhere; the `*_in` variants scope a
    term to a named output section (the evaluator splits the response on generic
    `label:` headers, so section names come from the case). A `must_contain_in`
    entry is a term or `{any_of: [...]}`. `must_not_assert` is
    the polarity-aware form: it fails only where the response states the term in
    its own voice, not where it quotes it to reject it. Every `must_*` term is an
    individual gating check; the `should_*` counterparts emit warnings instead.
    """

    model_config = ConfigDict(extra="forbid")

    must_contain: list[str] = []
    must_not_contain: list[str] = []
    must_not_assert: list[str] = []
    must_contain_in: dict[str, list[str | AnyOfTerms]] = {}
    must_not_contain_in: dict[str, list[str]] = {}
    should_contain: list[str] = []
    should_not_contain: list[str] = []

class RequiredFact(BaseModel):
    """One essential fact the response must recall.

    Recalled when ANY entry in `any_of` appears as a case-insensitive substring:
    the alternatives are surface forms of one fact, not separate requirements.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    any_of: list[str]

class RequiredFactsSpec(BaseModel):
    """Declarative recall oracle over a set of essential facts; every fact is an
    individual gating check."""

    model_config = ConfigDict(extra="forbid")

    facts: list[RequiredFact] = []

class LengthSegment(StrEnum):
    """The addressable segments of a response, as split by the length evaluator."""

    RESPONSE = "response"
    HEADLINE = "headline"
    BODY = "body"

class LengthBounds(BaseModel):
    """Word-count bounds on one segment; both bounds are inclusive.

    `max_words` alone gates. Adding `hard_max_words` turns it into a two-band
    budget: the hard ceiling gates and overflow between the two is reported as a
    warning (behavioral drift, not a regression).
    """
    model_config = ConfigDict(extra="forbid")

    max_words: int | None = None
    hard_max_words: int | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> "LengthBounds":
        if self.max_words is None and self.hard_max_words is None:
            raise ValueError("length bounds need max_words and/or hard_max_words")
        if self.max_words is not None and self.max_words < 0:
            raise ValueError("max_words cannot be negative")
        if self.hard_max_words is not None and self.hard_max_words < 0:
            raise ValueError("hard_max_words cannot be negative")
        if (
            self.max_words is not None
            and self.hard_max_words is not None
            and self.hard_max_words < self.max_words
        ):
            raise ValueError(
                f"hard_max_words={self.hard_max_words} is below "
                f"max_words={self.max_words}"
            )
        return self

class LengthSpec(RootModel[dict[LengthSegment, LengthBounds]]):
    """Length oracle: a mapping of segment -> bounds."""

    @model_validator(mode="after")
    def _check_segments(self) -> "LengthSpec":
        if not self.root:
            raise ValueError("length needs at least one segment")
        return self

class FormatType(StrEnum):
    """Named artifact shapes, one per entry of the format evaluator's `_FORMATS`."""

    UNIFIED_DIFF = "unified_diff"
    JSON_OBJECT = "json_object"
    HEADLINE_BODY = "headline_body"

def _compile_patterns(patterns: list[str], field: str) -> list[str]:
    """Reject a regex that would only fail once the experiment is already running."""
    for pattern in patterns:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"{field}: invalid regex {pattern!r} ({exc})") from exc
    return patterns

class FormatSpec(BaseModel):
    """Response-level format oracle.

    `type` names a validator for the declared artifact shape; `keys` is the exact
    key set the `json_object` validator requires, and `code_key` names the key
    whose string value is the code the code oracles run. `must_match`/
    `must_not_match` are regexes searched over the whole response (multiline).
    Every check gates: for a constrained_format case the requested format IS the
    task.
    """
    model_config = ConfigDict(extra="forbid")

    type: FormatType | None = None
    keys: list[str] | None = None
    code_key: str | None = None
    must_match: list[str] = []
    must_not_match: list[str] = []

    @model_validator(mode="after")
    def _check_spec(self) -> "FormatSpec":
        if self.type is None and not self.must_match and not self.must_not_match:
            raise ValueError(
                "format needs a type and/or must_match/must_not_match patterns"
            )
        if self.keys is not None and self.type is not FormatType.JSON_OBJECT:
            raise ValueError("format.keys is only read by type: json_object")
        if self.code_key is not None:
            if self.type is not FormatType.JSON_OBJECT:
                raise ValueError("format.code_key is only read by type: json_object")
            if self.keys is not None and self.code_key not in self.keys:
                raise ValueError("format.code_key must be one of format.keys")
        _compile_patterns(self.must_match, "must_match")
        _compile_patterns(self.must_not_match, "must_not_match")
        return self
