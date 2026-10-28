"""Export the calibration datasets as Label Studio tasks and labeling configs.

One project per agent. An annotator sees what the judge sees - the conversation
and the response, never the tool trace - and answers only the criteria the
item's case carries. Version, model and prompt stay out of the tasks; they go
to a separate key file, joined back through the opaque item id.

The key file also fixes the calibration/validation split. Every item is
annotated the same way and annotators never see the split: the calibration half
is what judge prompts and criteria may be adjusted against, the validation half
is where judge-human agreement is reported, untouched until then.
"""

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_judge_catalog, load_test_cases
from evaluators.format_evaluator import deliverable_missing
from evaluators.judges.checkeval import asked_criteria
from evaluators.judges.base import LLMJudgeBase
from models import MCQQuestion

SEED = 20261008
IN_DIR = ROOT / "storage" / "consolidated"
OUT_DIR = ROOT / "storage" / "label_studio"

# agent directory -> consolidated calibration file
AGENTS = {
    "prisma": "calib_prisma.jsonl",
    "incident_investigator": "calib_incident.jsonl",
    "ledgercore": "calib_ledgercore.jsonl",
}
# agent -> {pooled question id: prefix of the criteria it stands for}. The pooled
# criteria are one instrument: same option ladder and min_acceptable, differing
# only in stem, so they share a question whose text comes from the task.
POOLED = {"prisma": {"caveat": "caveat_"}}
SPLITS = ("calibration", "validation")

# Label Studio has no way to hide a question from task data, so each question
# sits in a Repeater over a task list that is empty when the criterion does not
# apply and holds one {id, text} entry when it does.
_QUESTION = """\
  <Repeater on="$q_{qid}" indexFlag="{{{{idx}}}}">
    <View className="question">
      <Text name="text_{qid}_{{{{idx}}}}" value="$q_{qid}[{{{{idx}}}}].text"/>
      <Choices name="{qid}_{{{{idx}}}}" toName="text_{qid}_{{{{idx}}}}" choice="single" required="true">
{choices}
      </Choices>
    </View>
  </Repeater>"""

_CONFIG = """\
<View>
  <Style>
    .columns {{ display: flex; gap: 24px; align-items: flex-start; }}
    .material {{ flex: 1 1 55%; min-width: 0; }}
    .questions {{ flex: 1 1 45%; min-width: 0; }}
    .question .lsf-richtext {{ white-space: pre-wrap; }}
    .question {{ border-top: 1px solid #ccc; padding: 12px 0; }}
    /* Label Studio sets every label element to weight 500, which reads as bold on a long MCQ option */
    .question label {{ font-weight: 400; }}
    /* the bracketed hotkey number beside each option; on an MCQ it reads as a score */
    .question .lsf-hint {{ display: none; }}
    .turn {{ border-left: 4px solid #999; border-radius: 4px; margin: 0 0 12px; padding: 8px 12px;
             background: rgba(128, 128, 128, 0.08); }}
    .turn.agent {{ border-left-color: #2f6fed; }}
    .turn.judged {{ border-left-color: #d9480f; background: rgba(217, 72, 15, 0.06); }}
    .speaker {{ font-weight: 700; font-size: 12px; letter-spacing: 0.04em; text-transform: uppercase;
                margin-bottom: 6px; }}
    .prose {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
    .code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px;
             white-space: pre; overflow-x: auto; margin: 8px 0; padding: 10px 12px; border-radius: 4px;
             background: rgba(128, 128, 128, 0.16); }}
  </Style>
  <View className="columns">
    <View className="material">
      <Header value="About the agent" size="5"/>
      <Text name="agent_description" value={description}/>
      <Header value="$context_label" size="5"/>
      <HyperText name="conversation" value="$conversation_html" inline="true"/>
      <Header value="Agent response - this is what you judge" size="5"/>
      <HyperText name="response" value="$response_html" inline="true"/>
    </View>
    <View className="questions">
      <Header value="Questions" size="5"/>
      <Text name="questions_hint" value="Answer after reading the conversation and the agent's response."/>
{questions}
    </View>
  </View>
</View>
"""


def render_text(text: str) -> str:
    """Text as HTML: escaped as written, fenced code blocks in monospace boxes.

    Nothing else is interpreted, so an annotator reads the same characters the
    judge does; only the fence lines themselves are replaced by the box.
    """
    parts, block, in_code = [], [], False

    def flush() -> None:
        body = escape("\n".join(block))
        if in_code:
            parts.append(f'<div class="code">{body}</div>')
        elif body.strip():
            parts.append(f'<div class="prose">{body.strip(chr(10))}</div>')
        block.clear()

    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            flush()
            in_code = not in_code
        else:
            block.append(line)
    flush()
    return "".join(parts)


def render_turn(speaker: str, text: str, kind: str) -> str:
    return (f'<div class="turn {kind}"><div class="speaker">{escape(speaker)}</div>'
            f'{render_text(text)}</div>')


def render_conversation(case) -> str:
    """The turns the judge is given, one labelled box per speaker."""
    turns = [(t.role, t.content) for t in case.conversation] + [("user", case.input)]
    return "".join(
        render_turn("User" if role == "user" else "Agent", content,
                    "user" if role == "user" else "agent")
        for role, content in turns
    )


def item_id(row: dict) -> str:
    key = "|".join(str(row[k]) for k in ("experiment", "version", "case_id", "run_number"))
    return hashlib.sha1(key.encode()).hexdigest()[:10]


def question_id(agent: str, criterion_id: str) -> str:
    """The labeling-config question a criterion is answered under."""
    for pooled, prefix in POOLED.get(agent, {}).items():
        if criterion_id.startswith(prefix):
            return pooled
    return criterion_id


def build_questions(agent: str) -> dict[str, list[tuple[str, str]]]:
    """Question id -> its (alias, label) choices, in catalog order."""
    catalog = load_judge_catalog(agent)
    questions = {c.id: [("yes", "Yes"), ("no", "No")] for c in catalog.checkeval}
    ladders: dict[str, MCQQuestion] = {}
    for q in catalog.mcq:
        qid = question_id(agent, q.id)
        first = ladders.setdefault(qid, q)
        if (q.options, q.min_acceptable) != (first.options, first.min_acceptable):
            raise ValueError(f"{q.id} cannot pool into '{qid}': its ladder differs from {first.id}")
        # worst -> best, the order the judge reads them in
        questions[qid] = [(o.id, o.label.strip()) for o in q.options]
    return questions


def build_config(agent: str, questions: dict[str, list[tuple[str, str]]]) -> str:
    blocks = []
    for qid, choices in questions.items():
        rendered = "\n".join(
            f"        <Choice alias={quoteattr(alias)} value={quoteattr(label)}/>"
            for alias, label in choices
        )
        blocks.append(_QUESTION.format(qid=qid, choices=rendered))
    description = (load_judge_catalog(agent).agent_description or "").strip()
    return _CONFIG.format(description=quoteattr(description), questions="\n".join(blocks))


def build_task(agent: str, row: dict, case, question_ids: list[str]) -> dict | None:
    """The Label Studio task for one output, or None when its case has no criterion.

    Annotators are asked what the judges are asked: on a non-deliverable the
    CheckEval judge keeps only the criteria that still apply and the MCQ judge
    steps aside. An output
    that loses every question that way still gets a task, with nothing in it; the
    export drops it once the order and the split are drawn (see `has_questions`).
    """
    spec = case.llm_judges
    if spec is None or (spec.checkeval is None and spec.mcq is None):
        return None
    criteria = []
    if spec.checkeval is not None:
        criteria += asked_criteria(spec.checkeval, row["response"], case)
    if spec.mcq is not None and not deliverable_missing(row["response"], case):
        criteria += spec.mcq.questions

    data = {
        "item_id": item_id(row),
        "conversation": LLMJudgeBase._format_conversation(case),
        "response": row["response"],
        "conversation_html": render_conversation(case),
        "response_html": render_turn("Agent", row["response"], "agent judged"),
        **{f"q_{qid}": [] for qid in question_ids},
    }
    for criterion in criteria:
        slot = data[f"q_{question_id(agent, criterion.id)}"]
        if slot:
            raise ValueError(f"{case.id}: two criteria land on one pooled question")
        slot.append({"id": criterion.id, "text": criterion.text.strip()})
    return {"data": data}


def has_questions(task: dict) -> bool:
    return any(v for k, v in task["data"].items() if k.startswith("q_"))


def assign_splits(key: list[dict], rng: random.Random) -> None:
    """Halve the items into calibration and validation, in place.

    The split is by output, not by case: several criteria live on a single case,
    and the judge is only ever run on these cases, so the target is unseen
    outputs of seen cases. Each case is halved, which balances the criteria; of
    its outputs, calibration takes those whose prompt and model it holds the
    fewest of so far, which balances the versions.
    """
    by_case: dict[str, list[dict]] = {}
    for entry in key:
        by_case.setdefault(entry["case_id"], []).append(entry)
    surplus: Counter = Counter()  # calibration minus validation, per prompt and per model
    odd_cases = 0
    for case_id in sorted(by_case):
        entries = by_case[case_id]
        rng.shuffle(entries)
        entries.sort(key=lambda e: surplus[e["prompt"]] + surplus[e["model"]])
        n_calibration = len(entries) // 2
        if len(entries) % 2:
            # odd cases hand their extra output to each half in turn
            n_calibration += odd_cases % 2
            odd_cases += 1
        for i, entry in enumerate(entries):
            entry["split"] = SPLITS[i >= n_calibration]
            for dim in ("prompt", "model"):
                surplus[entry[dim]] += 1 if i < n_calibration else -1


def group_by_case(tasks: list[dict], case_of: dict[str, str]) -> None:
    """Put each case's outputs side by side, in place, keeping the shuffled order.

    The conversation is the same for every output of a case, so an annotator
    reads it once per block. The label says when it changes without naming the case.
    """
    blocks: dict[str, list[dict]] = {}
    for task in tasks:
        blocks.setdefault(case_of[task["data"]["item_id"]], []).append(task)
    tasks.clear()
    # Dropped only here, after the shuffle and the split have been drawn over
    # every output, so that removing one never moves or re-splits another.
    kept = [[t for t in block if has_questions(t)] for block in blocks.values()]
    blocks = {i: block for i, block in enumerate(kept) if block}
    for number, block in enumerate(blocks.values(), start=1):
        for position, task in enumerate(block, start=1):
            task["data"]["context_label"] = (
                f"Conversation {number} of {len(blocks)} - response {position} of {len(block)}"
            )
            tasks.append(task)


def export(agent: str, source: Path) -> None:
    cases = {c.id: c for c in load_test_cases(agent)}
    questions = build_questions(agent)
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line]

    tasks, key, skipped = [], [], 0
    for row in rows:
        task = build_task(agent, row, cases[row["case_id"]], list(questions))
        if task is None:
            skipped += 1
            continue
        tasks.append(task)
        key.append({
            "item_id": task["data"]["item_id"],
            **{k: row[k] for k in ("experiment", "version", "model", "prompt", "case_id", "run_number")},
            "criteria": [e["id"] for k, v in task["data"].items() if k.startswith("q_") for e in v],
        })
    if len({k["item_id"] for k in key}) != len(key):
        raise ValueError(f"{agent}: item ids collide")
    rng = random.Random(SEED)
    # shuffled so annotators do not meet the outputs grouped by version
    rng.shuffle(tasks)
    assign_splits(key, rng)
    group_by_case(tasks, {k["item_id"]: k["case_id"] for k in key})

    asked = {t["data"]["item_id"] for t in tasks}
    unasked = len(key) - len(asked)
    key = [k for k in key if k["item_id"] in asked]

    out = OUT_DIR / agent
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.xml").write_text(build_config(agent, questions), encoding="utf-8")
    (out / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out / "key.jsonl", "w", encoding="utf-8") as f:
        for entry in key:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    judgments = sum(len(k["criteria"]) for k in key)
    print(f"{agent}: {len(tasks)} tasks, {len(questions)} questions in the config, "
          f"{judgments} judgments per annotator, {skipped} rows skipped (no criterion applies), "
          f"{unasked} dropped (non-deliverable with no question left), "
          + ", ".join(f"{sum(k['split'] == name for k in key)} {name}" for name in SPLITS))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=list(AGENTS), action="append",
                        help="agent to export; repeatable, default all")
    args = parser.parse_args()
    for agent in args.agent or AGENTS:
        export(agent, IN_DIR / AGENTS[agent])


if __name__ == "__main__":
    main()
