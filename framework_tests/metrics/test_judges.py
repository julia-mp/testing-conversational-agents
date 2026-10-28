from math import isnan

from pytest import approx

from metrics.judges import (
    DRIFT,
    GATE,
    UNKNOWN,
    JudgeRubric,
    MCQRubric,
    cell_judge_columns,
    config_judge_columns,
    judge_breakdown,
    load_judge_rubric,
    rubric_mismatches,
    rung_stability,
    run_judge_measures,
)

# A drift channel (threshold at the lowest rung) and a gate, on one agent.
RUBRIC = JudgeRubric(
    mcq={
        "engagement": MCQRubric(
            id="engagement",
            options=["facts_only", "framed_once", "question_visible", "pulls"],
            min_index=0,
        ),
        "caveat": MCQRubric(
            id="caveat",
            options=["dropped", "buried", "stated_in_place", "stated_up_front"],
            min_index=2,
        ),
    }
)


def mcq_details(*questions, judge_model="judge-x") -> dict:
    return {"mcq": {"judge_model": judge_model, "questions": list(questions)}}


def question(qid="engagement", ordinal=1, n_options=4, **extra) -> dict:
    return {
        "id": qid,
        "ordinal": ordinal,
        "n_options": n_options,
        "chosen": None,
        "min_acceptable": "facts_only",
        "passed": True,
        "reason": "",
        "error": None,
        **extra,
    }


def criterion(cid="accurate", passed=True, gating=True, answered=True) -> dict:
    return {
        "id": cid,
        "gating": gating,
        "passed": passed,
        "reason": "",
        "answered": answered,
    }


def run(
    version="v1",
    case_id="c1",
    run_number=1,
    ordinal=1,
    status="pass",
    warnings=(),
    judge_details=None,
    **extra,
) -> dict:
    """One record as it leaves `measures.add_measures`."""
    record = {
        "version": version,
        "model": "m",
        "prompt": "baseline",
        "case_id": case_id,
        "run_number": run_number,
        "status": status,
        "warnings": list(warnings),
        "judge_details": (
            mcq_details(question(ordinal=ordinal))
            if judge_details is None
            else judge_details
        ),
    }
    return {**record, **run_judge_measures(record), **extra}


# --- the rubric ------------------------------------------------------------


def test_channel_is_derived_from_where_the_threshold_sits() -> None:
    assert RUBRIC.channel("engagement") == DRIFT
    assert RUBRIC.channel("caveat") == GATE
    assert RUBRIC.drift_ids == ["engagement"]
    assert RUBRIC.ids_in_channel(GATE) == ["caveat"]


def test_unknown_question_is_not_an_error() -> None:
    """A stored question the rubric no longer defines keeps its rungs; only the
    classification is lost."""
    assert RUBRIC.channel("retired") == UNKNOWN
    assert RUBRIC.entry("retired") is None


def test_rubric_loads_from_the_real_agents() -> None:
    """The gate/drift split the thesis declares, read off judges.yaml."""
    assert load_judge_rubric("ledgercore").drift_ids == [
        "explanation_informativeness",
        "probe_conflict_transparency",
    ]
    assert load_judge_rubric("prisma").drift_ids == ["core_reader_engagement"]
    # The tool agent's one MCQ question gates; its drift signal is the traces.
    incident = load_judge_rubric("incident_investigator")
    assert incident.drift_ids == []
    assert incident.channel("general_ruled_out_justification") == GATE


def test_rubric_is_empty_for_an_agent_without_judges() -> None:
    assert load_judge_rubric("no_such_agent").mcq == {}


# --- per-run extraction ----------------------------------------------------


def test_rung_carries_the_ladder_it_was_chosen_from() -> None:
    measures = run_judge_measures(
        {"judge_details": mcq_details(question(ordinal=3, n_options=5))}
    )
    assert measures["judge_scores"]["mcq"] == {
        "engagement": {"ordinal": 3, "n_options": 5}
    }


def test_unanswered_question_is_omitted_not_zeroed() -> None:
    """Ordinal 0 is the worst rung, so a judge outage scored as 0 would read as
    the worst possible response."""
    measures = run_judge_measures(
        {
            "judge_details": mcq_details(
                question(qid="engagement", ordinal=None, passed=None, error="timeout"),
                question(qid="caveat", ordinal=2),
            )
        }
    )
    assert "engagement" not in measures["judge_scores"]["mcq"]
    assert measures["judge_misses"]["mcq"] == ["engagement"]
    # The questions that did answer are unaffected.
    assert measures["judge_scores"]["mcq"]["caveat"]["ordinal"] == 2


def test_checkeval_verdicts_are_extracted_with_their_gating() -> None:
    measures = run_judge_measures(
        {
            "judge_details": {
                "checkeval": {
                    "judge_model": "judge-x",
                    "criteria": [
                        criterion("accurate", passed=True, gating=True),
                        criterion("readable", passed=False, gating=False),
                    ],
                }
            }
        }
    )
    assert measures["judge_scores"]["checkeval"] == {
        "accurate": {"passed": True, "gating": True},
        "readable": {"passed": False, "gating": False},
    }


def test_unreturned_criterion_is_a_miss_not_a_failure() -> None:
    """The judge gates on it as False, but as a measurement it never happened:
    counting it as a failed criterion would blame the response for a judge outage."""
    measures = run_judge_measures(
        {
            "judge_details": {
                "checkeval": {
                    "criteria": [criterion("accurate", passed=False, answered=False)]
                }
            }
        }
    )
    assert measures["judge_scores"]["checkeval"] == {}
    assert measures["judge_misses"]["checkeval"] == ["accurate"]


def test_stepped_aside_is_recorded_from_the_warning() -> None:
    measures = run_judge_measures(
        {"warnings": ["no_deliverable:mcq", "length:too_long"], "judge_details": {}}
    )
    assert measures["judge_misses"]["stepped_aside"] == ["mcq"]
    assert measures["judge_scores"]["mcq"] == {}


def test_failed_judge_call_yields_no_scores() -> None:
    """`_error_result` stores an error envelope with no questions at all."""
    measures = run_judge_measures(
        {"judge_details": {"mcq": {"judge_model": "j", "error": "500", "raw": ""}}}
    )
    assert measures["judge_scores"]["mcq"] == {}
    assert measures["judge_misses"]["mcq"] == []
    assert measures["judge_misses"]["call_failed"] == ["mcq"]


def test_answered_call_is_not_a_call_failure() -> None:
    measures = run_judge_measures(
        {"judge_details": mcq_details(question(ordinal=None, error="timeout"))}
    )
    assert measures["judge_misses"]["mcq"] == ["engagement"]
    assert measures["judge_misses"]["call_failed"] == []


# --- ordinal spread --------------------------------------------------------


def test_identical_rungs_are_perfectly_stable() -> None:
    assert rung_stability([2, 2, 2], 4) == 1.0


def test_opposite_extremes_are_zero() -> None:
    assert rung_stability([0, 3], 4) == 0.0


def test_adjacent_disagreement_costs_one_rung_not_everything() -> None:
    """The point of an ordinal-aware measure: a modal-frequency agreement would
    score this the same as the two extremes."""
    adjacent = rung_stability([2, 3], 4)
    assert adjacent == approx(1 - 1 / 3)
    assert adjacent > rung_stability([0, 3], 4)


def test_stability_is_not_measurable_below_two_rungs() -> None:
    assert isnan(rung_stability([2], 4))
    assert isnan(rung_stability([], 4))


def test_stability_needs_a_known_ladder_length() -> None:
    """Without a scale to divide by the number would not be comparable to
    another question's."""
    assert isnan(rung_stability([1, 2], None))


def test_re_laddered_runs_lose_their_spread_but_keep_their_rungs() -> None:
    runs = [
        run(run_number=1, judge_details=mcq_details(question(ordinal=1, n_options=4))),
        run(run_number=2, judge_details=mcq_details(question(ordinal=2, n_options=5))),
    ]
    columns = cell_judge_columns(runs, RUBRIC)
    assert columns["mcq_engagement_n"] == 2
    assert columns["mcq_engagement_mean"] == approx(1.5)
    assert isnan(columns["mcq_engagement_rung_stability"])


# --- cell level ------------------------------------------------------------


def test_cell_reports_median_mean_and_range_per_drift_channel() -> None:
    runs = [run(run_number=i, ordinal=o) for i, o in enumerate([1, 1, 3], start=1)]
    columns = cell_judge_columns(runs, RUBRIC)
    assert columns["mcq_engagement_n"] == 3
    assert columns["mcq_engagement_median"] == 1
    # The mean is the sensitive one: the median cannot see this shift at all.
    assert columns["mcq_engagement_mean"] == approx(5 / 3)
    assert columns["mcq_engagement_min"] == 1
    assert columns["mcq_engagement_max"] == 3


def test_gates_get_no_flat_columns() -> None:
    """Their verdict is already a check; their rungs live in judge_breakdown."""
    runs = [run(judge_details=mcq_details(question(qid="caveat", ordinal=3)))]
    assert cell_judge_columns(runs, RUBRIC) == {}


def test_unanswered_channel_contributes_no_columns() -> None:
    """An absent measurement must not be readable as a low rung."""
    runs = [
        run(judge_details=mcq_details(question(ordinal=None, error="timeout"))),
    ]
    assert cell_judge_columns(runs, RUBRIC) == {}


# --- config level ----------------------------------------------------------


def test_config_averages_cell_means_not_runs() -> None:
    """A case that lost runs must not get a smaller vote."""
    cells = [
        # three runs averaging 1.0
        cell_judge_columns(
            [run(case_id="c1", run_number=i, ordinal=o)
             for i, o in enumerate([1, 1, 1], start=1)],
            RUBRIC,
        ),
        # one surviving run at 3
        cell_judge_columns([run(case_id="c2", ordinal=3)], RUBRIC),
    ]
    columns = config_judge_columns(cells, RUBRIC)
    assert columns["mcq_engagement_mean"] == approx(2.0)
    assert columns["mcq_engagement_cells"] == 2


def test_config_between_cell_sd_separates_a_broad_shift_from_one_case() -> None:
    uniform = [
        cell_judge_columns([run(case_id=case, ordinal=2)], RUBRIC)
        for case in ("c1", "c2", "c3")
    ]
    one_case = [
        cell_judge_columns([run(case_id="c1", ordinal=0)], RUBRIC),
        cell_judge_columns([run(case_id="c2", ordinal=3)], RUBRIC),
        cell_judge_columns([run(case_id="c3", ordinal=3)], RUBRIC),
    ]
    assert config_judge_columns(uniform, RUBRIC)["mcq_engagement_between_cell_sd"] == 0.0
    assert (
        config_judge_columns(one_case, RUBRIC)["mcq_engagement_between_cell_sd"] > 0.0
    )


def test_config_omits_a_channel_no_cell_measured() -> None:
    """A version whose judge never answered gets no drift column, rather than a
    column holding an empty mean."""
    cells = [
        cell_judge_columns(
            [run(case_id=case, judge_details=mcq_details())], RUBRIC
        )
        for case in ("c1", "c2")
    ]
    assert cells == [{}, {}]
    assert config_judge_columns(cells, RUBRIC) == {}


# --- nested breakdown ------------------------------------------------------


def test_breakdown_covers_gates_with_their_full_distribution() -> None:
    records = [
        run(
            run_number=i,
            judge_details=mcq_details(question(qid="caveat", ordinal=o)),
        )
        for i, o in enumerate([2, 2, 3], start=1)
    ]
    entry = judge_breakdown(records, RUBRIC)["v1"]["mcq"]["caveat"]
    assert entry["channel"] == GATE
    assert entry["min_acceptable_rung"] == 2
    assert entry["median"] == 2
    assert entry["distribution"] == [
        # Every rung the ladder offers, including the ones nobody chose: a zero
        # here is an observation, not a missing measurement.
        {"rung": 0, "option": "dropped", "count": 0},
        {"rung": 1, "option": "buried", "count": 0},
        {"rung": 2, "option": "stated_in_place", "count": 2},
        {"rung": 3, "option": "stated_up_front", "count": 1},
    ]


def test_breakdown_counts_unanswered_separately_from_rungs() -> None:
    records = [
        run(run_number=1, ordinal=2),
        run(run_number=2, judge_details=mcq_details(question(ordinal=None, error="x"))),
    ]
    entry = judge_breakdown(records, RUBRIC)["v1"]["mcq"]["engagement"]
    assert entry["n"] == 1
    assert entry["n_unanswered"] == 1


def test_breakdown_gives_a_should_criterion_a_real_denominator() -> None:
    """The reading `check_inventory` cannot give: a passing `should` emits no
    warning and no check, so counting warnings has no denominator."""
    records = [
        run(
            run_number=i,
            judge_details={
                "checkeval": {"criteria": [criterion("readable", passed=p, gating=False)]}
            },
        )
        for i, p in enumerate([True, True, False], start=1)
    ]
    entry = judge_breakdown(records, RUBRIC)["v1"]["checkeval"]["readable"]
    assert entry["gating"] is False
    assert entry["n_answered"] == 3
    assert entry["passed"] == 2
    assert entry["pass_rate"] == approx(2 / 3)


def test_breakdown_counts_step_asides_per_style() -> None:
    records = [
        run(run_number=1, warnings=["no_deliverable:mcq"], judge_details={}),
        run(run_number=2, warnings=["no_deliverable:mcq"], judge_details={}),
        run(run_number=3, ordinal=2),
    ]
    version = judge_breakdown(records, RUBRIC)["v1"]
    assert version["stepped_aside"] == {"mcq": 2}
    # The two step-asides are absent from the rung denominator.
    assert version["mcq"]["engagement"]["n"] == 1


def test_breakdown_keeps_a_retired_question_measurable() -> None:
    records = [run(judge_details=mcq_details(question(qid="retired", ordinal=1)))]
    entry = judge_breakdown(records, RUBRIC)["v1"]["mcq"]["retired"]
    assert entry["channel"] == UNKNOWN
    assert entry["median"] == 1
    assert entry["min_acceptable_rung"] is None
    # No ladder to name the rungs, but the rung that was chosen is still there.
    assert entry["distribution"] == [{"rung": 1, "option": None, "count": 1}]


# --- integrity -------------------------------------------------------------


def test_no_mismatch_when_the_rubric_matches_the_runs() -> None:
    assert rubric_mismatches([run(ordinal=2)], RUBRIC) == []


def test_mismatch_when_the_ladder_grew_since_the_run() -> None:
    records = [run(judge_details=mcq_details(question(ordinal=1, n_options=5)))]
    problems = rubric_mismatches(records, RUBRIC)
    assert len(problems) == 1
    assert "stored with 5 rungs" in problems[0]


def test_mismatch_when_the_question_is_no_longer_defined() -> None:
    records = [run(judge_details=mcq_details(question(qid="retired")))]
    assert "no longer defines it" in rubric_mismatches(records, RUBRIC)[0]


def test_mismatch_when_runs_disagree_on_the_ladder() -> None:
    records = [
        run(run_number=1, judge_details=mcq_details(question(ordinal=1, n_options=4))),
        run(run_number=2, judge_details=mcq_details(question(ordinal=1, n_options=5))),
    ]
    assert "disagree on the ladder length" in rubric_mismatches(records, RUBRIC)[0]


def test_breakdown_counts_failed_calls_outside_the_denominators() -> None:
    failed = {"checkeval": {"judge_model": "j", "error": "500", "raw": ""}}
    answered = {"checkeval": {"judge_model": "j", "criteria": [criterion()]}}
    records = [
        run(run_number=1, judge_details=failed),
        run(run_number=2, judge_details=answered),
    ]
    version = judge_breakdown(records, RUBRIC)["v1"]
    assert version["call_failed"] == {"checkeval": 1}
    assert version["checkeval"]["accurate"]["n_answered"] == 1
    assert version["checkeval"]["accurate"]["n_unanswered"] == 0
