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
