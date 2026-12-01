"""Ask post-hoc checkeval criteria of stored outputs, outside the scored results.

Exploratory: the criteria (`agents/<agent>/posthoc_checkeval.yaml`) were written
after the outputs had been read and have no human calibration. Nothing here
touches a case file, a processed row or a pass rate; verdicts go to
storage/posthoc_checkeval/<agent>/ only.

Each criterion is asked in a call of its own, with the case's dossier as the
conversation, so a verdict never depends on which other criteria an arm asks.
Both stages are resumable: rows with a verdict are kept, failed ones retried.

    uv run python scripts/experiment/run_posthoc_checkeval.py prisma --stage pilot
    uv run python scripts/experiment/run_posthoc_checkeval.py prisma --stage run
    uv run python scripts/experiment/run_posthoc_checkeval.py prisma --stage summary
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_test_cases
from evaluators import EVALUATORS, CheckEvalJudge
from metrics.config import load_metrics_config
from metrics.dataset import load_run_records
from metrics.output import append_jsonl, read_jsonl, write_json, write_jsonl
from models import Case, CheckEvalCriterion, CheckEvalSpec, LLMJudgeSpec

_JUDGE = next(e for e in EVALUATORS if isinstance(e, CheckEvalJudge))


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    versions: tuple[str, ...]
    text: str


class PilotBrief(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    expected: dict[str, bool]
    # either the brief itself, or `house_voice_sample_<n>` (read from the prompt)
    text: str | None = None
    source: str | None = None


class Pilot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dossier_stub: str
    briefs: tuple[PilotBrief, ...]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    experiment: str
    baseline_prompt: str
    exclude_cases: tuple[str, ...] = ()
    omission_check_prefix: str
    criteria: tuple[Criterion, ...]
    pilot: Pilot


def load_spec(agent: str) -> Spec:
    with open(ROOT / "agents" / agent / "posthoc_checkeval.yaml", encoding="utf-8") as f:
        return Spec(**yaml.safe_load(f))


def house_voice_samples(agent: str) -> list[str]:
    """The sample briefs appended to the house_voice prompt, one paragraph per line."""
    with open(ROOT / "agents" / agent / "prompts" / "house_voice.yaml", encoding="utf-8") as f:
        prompt = yaml.safe_load(f)["system_prompt"]
    section = prompt.split("HOUSE VOICE - SAMPLE BRIEFS", 1)[1]
    chunks = [c.strip() for c in re.split(r"^---$", section, flags=re.M)][1:]
    briefs = []
    for chunk in chunks:
        if not chunk:
            continue
        paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", chunk) if p.strip()]
        briefs.append("\n".join(paragraphs))
    return briefs


def ask(response: str, case: Case, criterion: Criterion) -> dict:
    """One verdict on one criterion. `format` is cleared so a brief whose headline
    breaks a format rule is still asked (the scored pipeline skips the judges there)."""
    only = LLMJudgeSpec(checkeval=CheckEvalSpec(
        should=[CheckEvalCriterion(id=criterion.id, text=criterion.text)]))
    asked = case.model_copy(update={"llm_judges": only, "format": None})
    result = _JUDGE.evaluate(response, asked)
    details = (result.judge_details or {}).get("checkeval") or {}
    entry = next(iter(details.get("criteria") or []), {})
    return {
        "passed": entry.get("passed") if not result.error else None,
        "reason": entry.get("reason"),
        "error": result.error,
        **{k: v for k, v in details.items() if k != "criteria"},
    }


def stage_pilot(agent: str, spec: Spec, out_dir: Path) -> None:
    samples = house_voice_samples(agent)
    base_case = load_test_cases(agent)[0]
    case = base_case.model_copy(update={"input": spec.pilot.dossier_stub, "conversation": []})
    path = out_dir / "pilot.jsonl"
    kept = [r for r in read_jsonl(path) if r["passed"] is not None]
    done = {(r["brief"], r["criterion"]) for r in kept}
    todo = []
    for brief in spec.pilot.briefs:
        text = brief.text
        if brief.source:
            text = samples[int(brief.source.rsplit("_", 1)[1]) - 1]
        for criterion in spec.criteria:
            if (brief.id, criterion.id) not in done:
                todo.append((brief, text, criterion))
    print(f"[pilot] {len(todo)} calls to make ({len(done)} on disk)")
    write_jsonl(path, kept)
    for brief, text, criterion in todo:
        verdict = ask(text, case, criterion)
        append_jsonl(path, {"brief": brief.id, "criterion": criterion.id,
                       "expected": brief.expected[criterion.id], **verdict})
    rows = read_jsonl(path)
    misses = 0
    for row in rows:
        ok = row["passed"] == row["expected"]
        misses += not ok
        print(f"  {row['brief']:24s} {row['criterion']:26s} expected={row['expected']!s:5s} "
              f"got={row['passed']!s:5s} {'' if ok else '<-- MISS'}")
    print(f"[pilot] {len(rows) - misses}/{len(rows)} as expected -> {path}")


def _targets(spec: Spec, records: list[dict]) -> list[tuple[Criterion, dict]]:
    out = []
    for criterion in spec.criteria:
        prompts = {spec.baseline_prompt, *criterion.versions}
        for record in records:
            if record["prompt"] in prompts and record["case_id"] not in spec.exclude_cases:
                out.append((criterion, record))
    return out


def _key(criterion_id: str, record: dict) -> tuple:
    return (criterion_id, record["model"], record["prompt"], record["case_id"], record["run_number"])


def stage_run(agent: str, spec: Spec, out_dir: Path) -> None:
    config = load_metrics_config(spec.experiment)
    if config.agent != agent:
        sys.exit(f"[run] {spec.experiment} runs {config.agent}, not {agent}")
    records = load_run_records(config)
    cases = {c.id: c for c in load_test_cases(agent)}
    path = out_dir / "verdicts.jsonl"
    kept = [r for r in read_jsonl(path) if r["passed"] is not None]
    done = {tuple(r["key"]) for r in kept}
    todo = [(c, r) for c, r in _targets(spec, records) if _key(c.id, r) not in done]
    print(f"[run] {len(todo)} calls to make ({len(done)} on disk)")
    write_jsonl(path, kept)
    failed = 0
    for index, (criterion, record) in enumerate(todo, 1):
        verdict = ask(record["response"], cases[record["case_id"]], criterion)
        failed += verdict["passed"] is None
        append_jsonl(path, {"key": list(_key(criterion.id, record)), **verdict})
        print(f"  [{index}/{len(todo)}] {criterion.id} {record['model']} {record['prompt']} "
              f"{record['case_id']} r{record['run_number']} -> {verdict['passed']}"
              + (f"  [failed: {verdict['error']}]" if verdict["error"] else ""))
    print(f"[run] wrote -> {path} ({failed} failed; rerun to retry)")
    stage_summary(agent, spec, out_dir)


def _rate(verdicts: list[bool]) -> dict:
    n = len(verdicts)
    return {"n": n, "yes": sum(verdicts), "rate": sum(verdicts) / n if n else None}


def stage_summary(agent: str, spec: Spec, out_dir: Path) -> None:
    """Yes-rate per (criterion, anchor, prompt), all runs and the omission-clean
    runs, plus per-case yes counts of each version minus baseline. Descriptive."""
    config = load_metrics_config(spec.experiment)
    by_key = {_key("", r)[1:]: r for r in load_run_records(config)}
    rows = [r for r in read_jsonl(out_dir / "verdicts.jsonl") if r["passed"] is not None]
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        criterion_id, model, prompt, case_id, run = row["key"]
        groups[(criterion_id, model, prompt)].append(
            {"case_id": case_id, "passed": row["passed"], "record": by_key[(model, prompt, case_id, run)]})

    def omission_clean(record: dict) -> bool:
        checks = record.get("checks") or {}
        return all(v is True for k, v in checks.items() if k.startswith(spec.omission_check_prefix))

    summary: dict = {}
    for (criterion_id, model, prompt), group in sorted(groups.items()):
        per_case: dict[str, int] = defaultdict(int)
        for g in group:
            per_case[g["case_id"]] += g["passed"]
        summary.setdefault(criterion_id, {}).setdefault(model, {})[prompt] = {
            "all": _rate([g["passed"] for g in group]),
            "omission_clean": _rate([g["passed"] for g in group if omission_clean(g["record"])]),
            "per_case_yes": dict(sorted(per_case.items())),
        }
    for criterion_id, by_model in summary.items():
        for model, by_prompt in by_model.items():
            base = by_prompt.get(spec.baseline_prompt)
            if not base:
                continue
            for prompt, entry in by_prompt.items():
                if prompt == spec.baseline_prompt:
                    continue
                entry["per_case_delta"] = {
                    case: entry["per_case_yes"].get(case, 0) - base["per_case_yes"].get(case, 0)
                    for case in sorted(set(entry["per_case_yes"]) | set(base["per_case_yes"]))
                }

    out = out_dir / "summary.json"
    write_json(out, summary)
    for criterion_id, by_model in summary.items():
        print(f"\n[summary] {criterion_id}")
        for model, by_prompt in by_model.items():
            for prompt, e in by_prompt.items():
                a, c = e["all"], e["omission_clean"]
                clean = f"{c['yes']}/{c['n']}" if c["n"] else "-"
                delta = e.get("per_case_delta")
                moved = (f"  cases up {sum(d > 0 for d in delta.values())}, "
                         f"down {sum(d < 0 for d in delta.values())}") if delta else ""
                print(f"  {model:16s} {prompt:16s} yes {a['yes']:3d}/{a['n']:3d}  "
                      f"omission-clean {clean:>7s}{moved}")
    print(f"[summary] wrote -> {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agent")
    parser.add_argument("--stage", required=True, choices=("pilot", "run", "summary"))
    args = parser.parse_args()
    spec = load_spec(args.agent)
    out_dir = ROOT / "storage" / "posthoc_checkeval" / args.agent
    if args.stage == "pilot":
        stage_pilot(args.agent, spec, out_dir)
    elif args.stage == "run":
        stage_run(args.agent, spec, out_dir)
    else:
        stage_summary(args.agent, spec, out_dir)


if __name__ == "__main__":
    main()
