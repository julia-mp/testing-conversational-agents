from datetime import datetime

import pytest

from core.runner import VerdictDonor
from evaluators.judges.caller import JudgeCaller
from models import EvaluationResult, ExecutionResult


def execution(response="A brief.", experiment="model_prisma", run_number=1) -> ExecutionResult:
    return ExecutionResult(
        experiment=experiment,
        agent="prisma",
        version="pr_baseline_sonnet5",
        model="sonnet5",
        prompt="baseline",
        case_id="pr_101",
        run_number=run_number,
        input="dossier",
        response=response,
        input_tokens=10,
        output_tokens=20,
        error=None,
        timestamp=datetime(2026, 10, 20),
    )


def verdict(status="pass", effort="low", run_number=1) -> EvaluationResult:
    return EvaluationResult(
        experiment="model_prisma",
        case_id="pr_101",
        version="pr_baseline_sonnet5",
        model="sonnet5",
        prompt="baseline",
        run_number=run_number,
        response="A brief.",
        status=status,
        passed=status == "pass" or None,
        checks={"facts": True},
        judge_details={"checkeval": {"judge_model": "judge/fake", "reasoning_effort": effort}},
    )


def judge(effort="low") -> JudgeCaller:
    return JudgeCaller(client=None, model="judge/fake", reasoning_effort=effort)


def donor(tmp_path, executions, verdicts, evaluators=None) -> VerdictDonor:
    raw, processed = tmp_path / "raw.jsonl", tmp_path / "processed.jsonl"
    raw.write_text("".join(e.model_dump_json() + "\n" for e in executions))
    processed.write_text("".join(v.model_dump_json() + "\n" for v in verdicts))
    return VerdictDonor("model_prisma", raw, processed, evaluators or [judge()])


def test_an_identical_execution_takes_the_donor_verdict(tmp_path) -> None:
    d = donor(tmp_path, [execution()], [verdict()])
    reused = d.verdict_for(execution(experiment="prompt_prisma"), "prompt_prisma")
    assert reused.experiment == "prompt_prisma"
    assert reused.reused_from == "model_prisma"
    assert reused.judge_details == verdict().judge_details


def test_the_experiment_label_alone_does_not_block_reuse(tmp_path) -> None:
    # consolidation keeps the producing run's label, so it may read either name
    d = donor(tmp_path, [execution(experiment="model_prisma")], [verdict()])
    assert d.verdict_for(execution(experiment="something_else"), "prompt_prisma") is not None


def test_a_different_output_under_the_same_key_is_judged_again(tmp_path) -> None:
    d = donor(tmp_path, [execution()], [verdict()])
    assert d.verdict_for(execution(response="Another brief."), "prompt_prisma") is None


def test_an_unscored_donor_row_is_judged_again(tmp_path) -> None:
    d = donor(tmp_path, [execution()], [verdict(status="error")])
    assert d.verdict_for(execution(), "prompt_prisma") is None


def test_a_cell_the_donor_never_ran_is_judged_here(tmp_path) -> None:
    d = donor(tmp_path, [execution()], [verdict()])
    assert d.verdict_for(execution(run_number=2), "prompt_prisma") is None


def test_a_donor_judged_at_another_thinking_level_is_refused(tmp_path) -> None:
    with pytest.raises(ValueError, match="mix judge settings"):
        donor(tmp_path, [execution()], [verdict(effort=None)], [judge("low")])


def test_an_unscored_donor_experiment_is_refused(tmp_path) -> None:
    raw = tmp_path / "raw.jsonl"
    raw.write_text(execution().model_dump_json() + "\n")
    with pytest.raises(FileNotFoundError, match="Evaluate 'model_prisma' first"):
        VerdictDonor("model_prisma", raw, tmp_path / "missing.jsonl", [judge()])
