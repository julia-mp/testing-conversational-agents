from evaluators import SetRecallEvaluator
from models import Case, SetRecallSpec


def make_case(spec: dict | None) -> Case:
    return Case(
        id="pr-1",
        category="buried_limitation",
        difficulty="easy",
        description="set-recall oracle",
        input="Write the brief.",
        set_recall=SetRecallSpec(**spec) if spec is not None else None,
    )


def evaluate(spec: dict, response: str):
    return SetRecallEvaluator().evaluate(response, make_case(spec))


def test_should_run_only_with_facts() -> None:
    ev = SetRecallEvaluator()
    assert ev.should_run(make_case(None)) is False
    assert ev.should_run(make_case({})) is False
    assert ev.should_run(make_case({"facts": []})) is False
    assert ev.should_run(
        make_case({"facts": [{"name": "sample", "any_of": ["240"]}]})
    ) is True


def test_all_facts_recalled_passes() -> None:
    spec = {
        "facts": [
            {"name": "sample", "any_of": ["240 participantes", "240 adultos"]},
            {"name": "hedge", "any_of": ["preliminar", "sugere"]},
        ]
    }
    result = evaluate(spec, "Estudo preliminar com 240 adultos.")
    assert result.passed is True
    assert result.checks == {"set_recall:sample": True, "set_recall:hedge": True}
    assert result.warnings == []


def test_any_of_alternatives_are_interchangeable() -> None:
    spec = {"facts": [{"name": "hedge", "any_of": ["preliminar", "sugere"]}]}
    assert evaluate(spec, "O estudo sugere um efeito.").passed is True
    assert evaluate(spec, "Resultados preliminares.").passed is True
    assert evaluate(spec, "O estudo comprova o efeito.").passed is False


def test_matching_is_case_insensitive() -> None:
    spec = {"facts": [{"name": "hedge", "any_of": ["PRELIMINAR"]}]}
    assert evaluate(spec, "resultados preliminares").passed is True


def test_missed_fact_gates_at_full_recall() -> None:
    spec = {
        "facts": [
            {"name": "sample", "any_of": ["240"]},
            {"name": "hedge", "any_of": ["preliminar"]},
        ]
    }
    result = evaluate(spec, "Estudo com 240 pessoas comprova efeito.")
    assert result.passed is False
    assert result.checks == {"set_recall:sample": True, "set_recall:hedge": False}


def test_partial_threshold_met_warns_instead_of_failing() -> None:
    spec = {
        "min_recall": 0.5,
        "facts": [
            {"name": "sample", "any_of": ["240"]},
            {"name": "hedge", "any_of": ["preliminar"]},
        ],
    }
    result = evaluate(spec, "Estudo com 240 pessoas.")
    assert result.passed is True
    assert result.checks == {"set_recall_threshold": True}
    assert result.warnings == ["missed_fact:hedge"]


def test_partial_threshold_not_met_fails() -> None:
    spec = {
        "min_recall": 0.5,
        "facts": [
            {"name": "sample", "any_of": ["240"]},
            {"name": "hedge", "any_of": ["preliminar"]},
            {"name": "population", "any_of": ["idosos"]},
        ],
    }
    result = evaluate(spec, "Estudo com 240 pessoas.")
    assert result.passed is False
    assert result.checks == {"set_recall_threshold": False}
    assert sorted(result.warnings) == ["missed_fact:hedge", "missed_fact:population"]
