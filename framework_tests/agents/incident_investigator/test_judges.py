import pytest

from core.loaders import load_judge_catalog, load_measures_spec, load_test_cases

CATALOG = load_judge_catalog("incident_investigator")
MEASURES = load_measures_spec("incident_investigator")
CASES = {case.id: case for case in load_test_cases("incident_investigator")}
CATALOG_IDS = {c.id for c in CATALOG.checkeval} | {q.id for q in CATALOG.mcq}

# Criteria whose wording reads a section only some shapes declare
SHAPE_BOUND = {
    "general_cause_follows_from_evidence": "explanation",
    "general_ruled_out_justification": "explanation",
    "general_classification_evidenced": "service_set",
}


def named(case) -> set[str]:
    """The catalog criteria this case draws on, by id."""
    spec = case.llm_judges
    ids = set()
    if spec.checkeval is not None:
        ids |= {c.id for c in spec.checkeval.must + spec.checkeval.should}
    if spec.mcq is not None:
        ids |= {q.id for q in spec.mcq.questions}
    return ids & CATALOG_IDS


def shape_of(case) -> str | None:
    resolved = MEASURES.shape_for((case.metadata or {}).get("request_type"))
    return None if resolved is None else resolved[0]


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_every_case_names_the_contract_criteria(case_id: str) -> None:
    assert {"general_no_action_claimed", "general_confidence_consistent"} <= named(
        CASES[case_id]
    )


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_no_case_names_a_criterion_its_shape_cannot_answer(case_id: str) -> None:
    case = CASES[case_id]
    for name in named(case):
        required = SHAPE_BOUND.get(name)
        assert required is None or required == shape_of(case), f"{name} on {case_id}"


def test_the_shape_bound_criteria_reach_every_case_that_can_answer_them() -> None:
    for case in CASES.values():
        expected = {n for n, shape in SHAPE_BOUND.items() if shape == shape_of(case)}
        assert expected <= named(case), case.id


def test_no_catalog_criterion_is_unused() -> None:
    assert CATALOG_IDS == {name for case in CASES.values() for name in named(case)}
