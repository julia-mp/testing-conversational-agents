"""Consolidate the Label Studio backups into one committed annotation file per agent.

Reads a backup folder (one `project_<id>.json` export per project), applies the
exclusions and resolutions below, converts every answer to the label the
agreement code works on, and writes

    storage/label_studio/<agent>/annotations.jsonl

One row per (item, criterion, annotator):

    {"item_id": "786ca42a7f", "criterion": "caveat",
     "source_criterion": "caveat_creatine_scope", "annotator": 4,
     "answer": "qualifies_the_finding", "label": 3}

* criterion: the unit's criterion. The pooled `caveat_*` family is `caveat`;
  `source_criterion` keeps the dossier-specific id the task asked, which is the
  id the judge's verdict carries. Equal to `criterion` everywhere else.
* answer: the choice alias as Label Studio stored it ("yes", "no", or an MCQ
  option id), kept so the file stays readable and the conversion re-checkable.
* label: bool for checkeval (yes -> True), rung index for MCQs (position of the
  option in judges.yaml, 0 = lowest). The conversion happens once, here.
"""

import argparse
import json
import sys
from pathlib import Path

from backup_label_studio import BACKUP_DIR
from push_label_studio import EXPORT_DIR

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loaders import load_judge_catalog

# Label Studio project id -> agent directory (under agents/ and EXPORT_DIR)
PROJECTS = {
    6: "ledgercore",
    7: "prisma",
    8: "incident_investigator",
}

# Rostered annotators per project (Label Studio user ids). Every task gets 5.
# On Incident the fifth rating comes from u15 on 43 tasks and from u11 on the
# other 45
ROSTER = {
    6: [2, 7, 14, 3, 13],
    7: [4, 5, 8, 10, 9],
    8: [2, 12, 6, 15, 3, 11],
}

# Annotations whose result was changed by someone other than their author
RESTORE_ORIGINAL: dict[int, str] = {
    259: "2026-10-22_234004",
    279: "2026-10-22_234004",
    281: "2026-10-22_234004",
}

# agent -> {pooled criterion: prefix of the criteria it stands for}; mirrors
# POOLED in export_label_studio.py.
POOLED = {"prisma": {"caveat": "caveat_"}}


def load_backup(folder: Path, project: int) -> list[dict]:
    """The task list of one project export."""
    return json.loads((folder / f"project_{project}.json").read_text(encoding="utf-8"))


def original_result(annotation_id: int, folder: str, project: int) -> list[dict]:
    """The result an annotation held in an older backup."""
    for task in load_backup(BACKUP_DIR / folder, project):
        for annotation in task["annotations"]:
            if annotation["id"] == annotation_id:
                return annotation["result"]
    raise ValueError(f"annotation {annotation_id} is not in backup {folder}")


def submitted_annotations(task: dict, roster: list[int]) -> list[dict]:
    """The task's annotations that count: by a rostered annotator, not cancelled.

    A rater gives one label per unit, so when an annotator submitted more than
    once the latest annotation stays. Applies RESTORE_ORIGINAL.
    """
    kept = [a for a in task["annotations"]
            if a["completed_by"] in roster and not a["was_cancelled"]]

    latest = {a["completed_by"]: a for a in sorted(kept, key=lambda a: a["id"])}

    return [
        {**a, "result": original_result(a["id"], RESTORE_ORIGINAL[a["id"]], task["project"])}
        if a["id"] in RESTORE_ORIGINAL else a
        for a in latest.values()
    ]


def answers(annotation: dict, task: dict) -> list[tuple[str, str, str]]:
    """(criterion, source_criterion, answer) for each question answered.

    `from_name` is "<question id>_<repeater index>", e.g. "caveat_0"; the
    question id is the criterion. For a pooled question the source criterion
    is the id in the task data, `task["data"]["q_<question id>"][0]["id"]`.
    """
    found = []
    for result in annotation["result"]:
        criterion = result["from_name"].rsplit("_", 1)[0]
        source = task["data"][f"q_{criterion}"][0]["id"]
        found.append((criterion, source, result["value"]["choices"][0]))
    return found


def to_label(criterion: str, answer: str, catalog) -> bool | int:
    """The agreement label for one answer, as described in the module docstring.

    `criterion` is the id judges.yaml knows, so the source criterion for a pooled
    question. Raises on an answer that is not a valid option, rather than guessing.
    """
    if criterion in {c.id for c in catalog.checkeval}:
        return {"yes": True, "no": False}[answer]

    for question in catalog.mcq:
        if question.id == criterion:
            return [option.id for option in question.options].index(answer)

    raise ValueError(f"no criterion named '{criterion}' in judges.yaml")


def consolidate(folder: Path, project: int) -> list[dict]:
    """Every row of one project's annotations.jsonl."""
    catalog = load_judge_catalog(PROJECTS[project])
    rows = []
    for task in load_backup(folder, project):
        for annotation in submitted_annotations(task, ROSTER[project]):
            for criterion, source, answer in answers(annotation, task):
                rows.append({
                    "item_id": task["data"]["item_id"],
                    "criterion": criterion,
                    "source_criterion": source,
                    "annotator": annotation["completed_by"],
                    "answer": answer,
                    "label": to_label(source, answer, catalog),
                })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path,
                        help=f"backup folder to consolidate, e.g. {BACKUP_DIR}/2026-11-02_...")
    parser.add_argument("--out", type=Path, default=EXPORT_DIR,
                        help=f"writes <out>/<agent>/annotations.jsonl (default {EXPORT_DIR})")
    args = parser.parse_args()

    for project, agent in PROJECTS.items():
        rows = consolidate(args.backup, project)
        out = args.out / agent / "annotations.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

        items = {user: set() for user in ROSTER[project]}
        for row in rows:
            items[row["annotator"]].add(row["item_id"])
        progress = ", ".join(f"u{user}: {len(done)}" for user, done in items.items())
        print(f"{agent}: {len(rows)} rows -> {out}\n  items per annotator: {progress}")


if __name__ == "__main__":
    main()
