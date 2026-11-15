import pytest
from pydantic import ValidationError

from core.loaders import load_pairwise_questions
from models import JudgeCatalog, LLMJudgeSpec


def ladder(id_: str) -> dict:
    return {
        "id": id_,
        "text": f"question {id_}",
        "options": [{"id": "bad", "label": "bad"}, {"id": "good", "label": "good"}],
        "min_acceptable": "good",
    }


CATALOG = JudgeCatalog(
    checkeval=[
        {"id": "shared", "text": "a shared criterion"},
        {"id": "other", "text": "another shared criterion"},
    ],
    mcq=[ladder("shared_ladder")],
)

OWN = {"id": "own", "text": "the case's own"}


def spec(**kwargs) -> LLMJudgeSpec:
    return LLMJudgeSpec(**kwargs).resolved(CATALOG)


def must(s: LLMJudgeSpec) -> list[str]:
    return [c.id for c in s.checkeval.must]


def test_a_named_criterion_is_replaced_by_its_catalog_text() -> None:
    [criterion] = spec(checkeval={"must": ["shared"]}).checkeval.must
    assert (criterion.id, criterion.text) == ("shared", "a shared criterion")


def test_names_and_inline_criteria_mix_in_one_list_and_keep_their_order() -> None:
    resolved = spec(checkeval={"must": ["shared", OWN, "other"]})
    assert must(resolved) == ["shared", "own", "other"]


def test_the_case_decides_whether_a_named_criterion_gates() -> None:
    assert must(spec(checkeval={"must": ["shared"]})) == ["shared"]
    gentle = spec(checkeval={"should": ["shared"]})
    assert must(gentle) == [] and [c.id for c in gentle.checkeval.should] == ["shared"]


def test_a_named_question_is_replaced_by_its_catalog_definition() -> None:
    [question] = spec(mcq={"questions": ["shared_ladder"]}).mcq.questions
    assert question.min_acceptable == "good"
    assert [o.id for o in question.options] == ["bad", "good"]


def test_an_unknown_name_is_a_load_error() -> None:
    with pytest.raises(ValueError, match="no checkeval criterion named 'typo'"):
        spec(checkeval={"must": ["shared", "typo"]})


def test_a_name_from_another_style_does_not_resolve() -> None:
    with pytest.raises(ValueError, match="no checkeval criterion named 'shared_ladder'"):
        spec(checkeval={"must": ["shared_ladder"]})


def test_a_name_repeated_across_the_lists_is_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicate criterion id"):
        LLMJudgeSpec(checkeval={"must": ["shared"], "should": ["shared"]})


def test_an_inline_criterion_may_not_reuse_a_name_in_the_same_list() -> None:
    with pytest.raises(ValidationError, match="duplicate criterion id"):
        LLMJudgeSpec(checkeval={"must": ["shared", {"id": "shared", "text": "collides"}]})


def test_naming_a_criterion_without_a_catalog_is_an_error() -> None:
    with pytest.raises(ValueError, match="no judges.yaml"):
        LLMJudgeSpec(checkeval={"must": ["shared"]}).resolved(None)


def test_a_spec_with_no_names_is_left_alone() -> None:
    own = LLMJudgeSpec(checkeval={"must": [OWN]})
    assert own.resolved(CATALOG) is own
    assert own.resolved(None) is own


def test_an_empty_judge_block_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one judge style"):
        LLMJudgeSpec()


def test_a_catalog_id_repeated_across_styles_is_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicate catalog criterion id"):
        JudgeCatalog(checkeval=[{"id": "x", "text": "t"}], mcq=[ladder("x")])


def test_an_empty_catalog_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one criterion"):
        JudgeCatalog()


def test_pairwise_questions_take_the_agent_from_their_directory() -> None:
    questions = load_pairwise_questions("ledgercore")
    assert [q.id for q in questions] == ["ledgercore_informativeness"]
    assert questions[0].agent == "ledgercore"


def test_an_agent_without_pairwise_yaml_has_no_questions() -> None:
    assert load_pairwise_questions("incident_investigator") == []
