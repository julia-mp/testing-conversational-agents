import pytest
from pydantic import ValidationError

from models import Case, ConversationTurn


def make_case(**overrides) -> Case:
    data = dict(
        id="pr_999",
        category="faithful",
        difficulty="easy",
        description="multi-turn shape",
        input="Encurta a nota.",
    )
    data.update(overrides)
    return Case(**data)


def test_conversation_defaults_to_empty() -> None:
    case = make_case()
    assert case.conversation == []


def test_conversation_parses_role_content_turns() -> None:
    case = make_case(
        conversation=[
            {"role": "user", "content": "Prisma, prepara a nota? Dossiê abaixo."},
            {"role": "assistant", "content": "Título\n\nCorpo da nota."},
        ]
    )
    assert [t.role for t in case.conversation] == ["user", "assistant"]
    assert all(isinstance(t, ConversationTurn) for t in case.conversation)


def test_conversation_rejects_unknown_role() -> None:
    with pytest.raises(ValidationError):
        make_case(conversation=[{"role": "system", "content": "nope"}])


def test_conversation_turns_dump_to_provider_shape() -> None:
    # TextAgent forwards `[turn.model_dump() for turn in case.conversation]`
    # as conversation_history; the client extends `messages` with it as-is.
    case = make_case(
        conversation=[{"role": "assistant", "content": "Título\n\nCorpo."}]
    )
    dumped = [turn.model_dump() for turn in case.conversation]
    assert dumped == [{"role": "assistant", "content": "Título\n\nCorpo."}]


# A mistyped key used to be dropped in silence, which in a regression framework
# means an oracle that never runs and a case that passes for the wrong reason.
# Every spec model forbids extras, so the case file fails to load instead.

def test_unknown_top_level_key_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unit_test"):
        make_case(unit_test=[{"description": "d", "assertion": "assert True"}])


def test_unknown_key_inside_a_spec_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must_conatin"):
        make_case(checks={"must_conatin": ["Money"]})
    with pytest.raises(ValidationError, match="any_off"):
        make_case(set_recall={"facts": [{"name": "n", "any_off": ["x"]}]})
    with pytest.raises(ValidationError, match="tol"):
        make_case(tool_calls={"required": [{"tol": "search_logs"}]})


def test_a_well_formed_case_still_loads() -> None:
    case = make_case(
        checks={"must_contain": ["Money"]},
        structural={"no_floats": True, "has_docstrings": {"except": ["_fmt"]}},
        format={"type": "headline_body", "must_not_match": [r"\*\*"]},
        length={"headline": {"max_words": 12, "hard_max_words": 20}},
    )
    assert case.structural.root["has_docstrings"].excepted == ["_fmt"]
    assert case.format.type == "headline_body"
    assert case.length.root["headline"].hard_max_words == 20


# `fixture` used to carry both forms: inline SQL for the code agent, a world
# filename for the tool-using one, told apart only by which agent owned the case.

def test_the_two_fixture_forms_are_separate_fields() -> None:
    assert make_case(fixture_sql="CREATE TABLE accounts (id INTEGER);").fixture_file is None
    assert make_case(fixture_file="single_cause.yaml").fixture_sql is None


def test_a_case_cannot_seed_two_worlds() -> None:
    with pytest.raises(ValidationError, match="not both"):
        make_case(fixture_sql="CREATE TABLE t (id INTEGER);", fixture_file="x.yaml")
