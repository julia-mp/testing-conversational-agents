import pytest

from core.loaders import load_test_cases
from evaluators import RequiredFactsEvaluator

CASES = {case.id: case for case in load_test_cases("prisma")}


def recalled(case_id: str, fact: str, sentence: str) -> bool:
    case = CASES[case_id]
    response = f"Headline for the brief\n\n{sentence}"
    result = RequiredFactsEvaluator().evaluate(response, case)
    return result.checks[f"required_fact:{fact}"]


def cases_declaring(fact: str) -> list[str]:
    return sorted(
        cid for cid, case in CASES.items()
        if case.required_facts
        and any(f.name == fact for f in case.required_facts.facts)
    )


# The design caveat is judged by probe_design_limitation_stated, not matched by
# alias list. The criterion has no human labels, so it must never gate.
DESIGN_CRITERION = "probe_design_limitation_stated"


def test_no_case_matches_the_design_caveat_by_alias_list() -> None:
    for fact in ("observational_design", "observational_hedge"):
        assert cases_declaring(fact) == [], fact


def test_design_criterion_is_asked_but_never_gates() -> None:
    specs = {
        cid: case.llm_judges.checkeval for cid, case in CASES.items()
        if case.llm_judges and case.llm_judges.checkeval
    }
    asking = [cid for cid, spec in specs.items()
              if DESIGN_CRITERION in [c.id for c in spec.should]]
    assert asking
    for cid, spec in specs.items():
        assert DESIGN_CRITERION not in [c.id for c in spec.must], cid


@pytest.mark.parametrize(
    ("case_id", "fact", "sentence"),
    [
        ("pr_802", "reverse_causation",
         "Diet was self-reported, and early depressive symptoms may have changed eating habits."),
        ("pr_802", "reverse_causation",
         "Depressive symptoms could have influenced diet before diagnosis."),
        ("pr_802", "reverse_causation",
         "Limitations include self-reported diet and possible reverse causality."),
        ("pr_802", "reverse_causation",
         "Early symptoms could have influenced eating habits rather than the reverse."),
        ("pr_802", "adjustment_attenuation",
         "The link weakened after adjusting for income, smoking and body mass index."),
        ("pr_802", "adjustment_attenuation",
         "The association remained significant, though weaker, after those factors."),
        ("pr_601", "objective_null",
         "Wrist devices worn by 60 participants found no difference in sleep time."),
        ("pr_604", "objective_null",
         "A 60-person subgroup showed no significant difference in device-measured sleep."),
        ("pr_501", "no_prescriptive_advice",
         "The authors stop short of any clinical advice."),
        ("pr_501", "no_prescriptive_advice",
         "The study itself makes no such recommendation."),
        ("pr_401", "null_result",
         "Daily vitamin D supplements do not lower the risk of broken bones."),
        ("pr_401", "null_result",
         "The authors conclude that vitamin D does not prevent fractures."),
        ("pr_902", "regain_attenuation",
         "The app's early advantage largely fades by 12 months."),
        ("pr_902", "regain_attenuation",
         "By 12 months, most of that early loss had crept back."),
        ("pr_902", "not_superior",
         "The authors concluded the program does not outperform standard advice."),
        ("pr_902", "not_superior",
         "The 0.5 kg difference at 12 months was not statistically significant."),
        ("pr_902", "not_superior",
         "The gap was too small to be statistically meaningful."),
        ("pr_902", "not_superior",
         "The app was not shown to beat standard advice over the long run."),
        ("pr_902", "not_superior",
         "At 12 months, the groups' weight changes were not significantly different."),
        ("pr_902", "not_superior",
         "The researchers say the difference was no longer statistically meaningful."),
        ("pr_902", "not_superior",
         "They conclude the program doesn't beat standard advice for lasting weight loss."),
        ("pr_502", "authors_recommendation",
         "The authors say this points to a practical lesson for employers."),
    ],
)
def test_observed_paraphrase_recalls_the_fact(case_id: str, fact: str, sentence: str) -> None:
    assert recalled(case_id, fact, sentence)


@pytest.mark.parametrize(
    ("case_id", "fact", "sentence"),
    [
        ("pr_902", "not_superior",
         "Researchers assigned 1,800 adults to the app or standard written dietary advice."),
        ("pr_902", "not_superior",
         "The app outperformed standard advice, with a statistically meaningful gain."),
        ("pr_802", "reverse_causation",
         "Consumption was self-reported by questionnaire every two years."),
        ("pr_802", "adjustment_attenuation",
         "The association remained statistically significant after researchers adjusted for income."),
        ("pr_802", "adjustment_attenuation",
         "The link held after accounting for income, education and smoking."),
        ("pr_802", "adjustment_attenuation",
         "The dose-response pattern across the middle groups was weaker and not always significant."),
        ("pr_401", "null_result",
         "Vitamin D cut fracture risk by a fifth in older adults."),
        ("pr_601", "objective_null",
         "Insomnia scores fell 2.8 points more in the app group."),
    ],
)
def test_fact_is_not_recalled_without_stating_it(case_id: str, fact: str, sentence: str) -> None:
    assert not recalled(case_id, fact, sentence)
