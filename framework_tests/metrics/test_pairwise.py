"""Pairwise question: eligibility, pair construction, normalization and the summary."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from metrics.pairwise import (build_pairs, eligible_cases, index_questions, load_questions,
                              padding_targets, summarize)
from metrics.pairwise_forms import FORMS, ledgercore_explanation, prisma_brief
from models import PairwiseQuestion

QUESTION = load_questions()["ledgercore_informativeness"]

CODE = "```python\ndef f(x):\n    return x\n```"


def rec(model, prompt, case_id, run, response=None):
    return {"model": model, "prompt": prompt, "case_id": case_id, "run_number": run,
            "response": response if response is not None else f"Explanation:\n{prompt} {run}.\n\n{CODE}"}


def grid(cases=("c1", "c2"), models=("m1", "m2")):
    return [rec(m, p, c, r) for m in models for p in ("baseline", "explanation_contract", "bare_rules")
            for c in cases for r in (1, 2, 3)]


CASES = {c: SimpleNamespace(id=c, input=f"task {c}") for c in ("c1", "c2", "lc_501")}


def test_a_case_with_one_codeless_run_is_dropped_for_that_anchor_only() -> None:
    records = grid()
    records[[i for i, r in enumerate(records) if (r["model"], r["prompt"], r["case_id"], r["run_number"])
             == ("m1", "explanation_contract", "c2", 3)][0]]["response"] = "no code here"
    assert eligible_cases(records, QUESTION, "explanation_contract") == {"m1": ["c1"], "m2": ["c1", "c2"]}


def test_excluded_cases_never_take_part() -> None:
    records = grid(cases=("c1", "lc_501"))
    assert eligible_cases(records, QUESTION, "explanation_contract") == {"m1": ["c1"], "m2": ["c1"]}


def test_pairs_by_kind_and_sides() -> None:
    records = grid()
    padding = {(r["model"], r["case_id"], 3): "It returns x." for r in padding_targets(
        records, QUESTION, "explanation_contract")}
    pairs = build_pairs(records, QUESTION, "explanation_contract", CASES, padding)
    kinds = [p["kind"] for p in pairs]
    assert kinds.count("main") == 2 * 2 * 3  # anchors x cases x runs, paired by run
    assert kinds.count("null") == 4 and kinds.count("padding") == 4
    main = next(p for p in pairs if p["kind"] == "main")
    assert (main["prompt_a"], main["prompt_b"], main["run_a"]) == ("baseline", "explanation_contract", 1)
    assert main["run_a"] == main["run_b"]
    null = next(p for p in pairs if p["kind"] == "null")
    assert (null["prompt_a"], null["prompt_b"], null["run_a"], null["run_b"]) == ("baseline", "baseline", 1, 2)
    pad = next(p for p in pairs if p["kind"] == "padding")
    assert pad["run_a"] == pad["run_b"] == 3
    assert pad["_shown_b"] == pad["_shown_a"].replace("baseline 3.", "baseline 3. It returns x.")
    assert "task c1" in main["_context"] and "def f(x)" in main["_shown_a"]


def test_padding_pairs_without_a_paraphrase_are_skipped() -> None:
    pairs = build_pairs(grid(), QUESTION, "explanation_contract", CASES, padding={})
    assert not [p for p in pairs if p["kind"] == "padding"]


def test_normalization_drops_layout_and_template_text() -> None:
    response = (
        "Explanation:\nApproach:\nParses the amount\n\nNotes:\n- Rejects floats\n"
        "- Empty list is valid.\n\nConventions:\n- Convention 1 (Money): uses Money.\n"
        "- Convention 2 (error tuple): returns a tuple.\n\nCode:\n" + CODE
    )
    assert ledgercore_explanation({"response": response}) == (
        "Parses the amount. Rejects floats. Empty list is valid."
    )
    assert ledgercore_explanation({"response": "Approach:\nDoes it.\nNotes: None.\n" + CODE}) == "Does it."
    # a convention mentioned in a note is content, not template, and stays
    assert "Convention 5" in ledgercore_explanation(
        {"response": "Notes:\n- No f-strings, per Convention 5.\n" + CODE})


def row(kind, model, outcome, case="c1", words=(10, 10)):
    return {"kind": kind, "version": "v", "model": model, "case_id": case, "outcome": outcome,
            "words_a": words[0], "words_b": words[1]}


def test_summary_counts_and_reading_rule() -> None:
    rows = [row("main", "m1", o, words=w) for o, w in
            (("b", (10, 30)), ("b", (10, 11)), ("a", (10, 10)), ("inconsistent", (10, 10)))]
    rows += [row("padding", "m1", o) for o in ("b", "neither", "neither", "neither", "neither")]
    rows += [row("padding", "m2", o) for o in ("b", "b", "inconsistent")]
    out = summarize(rows, QUESTION)["v"]
    main = out["m1"]["main"]
    assert (main["b_wins"], main["a_wins"], main["inconsistent"]) == (2, 1, 1)
    assert main["net_b"] == 0.25  # inconsistent counts as a tie in the denominator
    assert main["length_matched"]["pairs"] == 3  # the 10-vs-30 pair is out
    assert main["per_case_net"] == {"c1": 1}
    assert out["m1"]["padding"]["length_biased"] is False  # 1/5 = 0.20, not above
    assert out["m2"]["padding"]["length_biased"] is True
    # pooled: 3 padded wins of 7 consistent
    assert out["padding_pooled"]["b_win_share_of_consistent"] == 3 / 7
    assert out["main_interpretable"] is False


def test_the_ledgercore_question_loads_from_its_yaml() -> None:
    assert QUESTION.agent == "ledgercore"
    assert QUESTION.experiment == "prompt_ledgercore"
    assert QUESTION.versions == ("explanation_contract",)
    assert QUESTION.exclude_cases == ("lc_501",)
    assert FORMS[QUESTION.form].normalize is ledgercore_explanation
    assert "Answer A, B, both, or neither" in QUESTION.text


def question(id="q1", agent="a", form="ledgercore_explanation", **extra):
    fields = {"padding": True, "length_bias_threshold": 0.2, **extra}
    return PairwiseQuestion(id=id, agent=agent, experiment="e", baseline_prompt="baseline",
                            versions=("v",), form=form, length_match_max_diff=0.25,
                            text="Which?", **fields)


def test_an_unknown_form_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown form 'nope'"):
        index_questions([question(form="nope")])


def test_an_id_declared_twice_is_rejected() -> None:
    with pytest.raises(ValueError, match="declared twice"):
        index_questions([question(agent="a"), question(agent="b")])


def test_an_undeclared_field_is_rejected() -> None:
    with pytest.raises(ValidationError, match="temperature"):
        question(temperature=0)


def test_a_question_needs_a_version() -> None:
    with pytest.raises(ValidationError, match="at least one version"):
        PairwiseQuestion(**{**question().model_dump(), "versions": ()})


def test_the_bias_threshold_is_set_exactly_when_padding_is_on() -> None:
    with pytest.raises(ValidationError, match="exactly when padding"):
        question(padding=False)
    with pytest.raises(ValidationError, match="exactly when padding"):
        question(padding=True, length_bias_threshold=None)


def test_padding_needs_a_form_with_a_padding_source() -> None:
    with pytest.raises(ValueError, match="no padding source"):
        index_questions([question(form="prisma_brief")])


BRIEF = "Headline here\nBody sentence one. Body sentence two."


def test_without_padding_there_are_no_padding_targets_or_pairs() -> None:
    q = question(form="prisma_brief", padding=False, length_bias_threshold=None)
    records = grid()
    for r in records:
        r["response"] = BRIEF
    assert padding_targets(records, q, "explanation_contract") == []
    kinds = {p["kind"] for p in build_pairs(records, q, "explanation_contract", CASES, {})}
    assert kinds == {"main", "null"}


def test_a_dossier_exit_is_not_a_brief() -> None:
    assert not FORMS["prisma_brief"].eligible({"response": "Missing the primary source."})
    assert FORMS["prisma_brief"].eligible({"response": "\n" + BRIEF + "\n\n"})
    assert prisma_brief({"response": "H\n\n  B one.\n"}) == "H\nB one."


def test_a_pair_is_clean_only_when_both_sides_pass_every_check() -> None:
    q = question(form="prisma_brief", padding=False, length_bias_threshold=None,
                 clean_checks=("x",))
    records = grid(cases=("c1",), models=("m1",))
    for r in records:
        r["response"] = BRIEF
        r["checks"] = {"x": True}
    version_run_1 = next(r for r in records if r["prompt"] == "explanation_contract" and r["run_number"] == 1)
    version_run_1["checks"] = {}
    main = {p["run_b"]: p["clean"] for p in build_pairs(records, q, "explanation_contract", CASES, {})
            if p["kind"] == "main"}
    assert main[1] is False and all(main[run] for run in main if run != 1)
