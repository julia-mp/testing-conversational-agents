"""Check that the latest Label Studio backup contains every earlier one.

Compares each earlier backup folder with the latest, per project file, matching
tasks, annotations and drafts by id. If nothing is reported missing or changed,
the earlier folders hold nothing the latest lacks and can be deleted.

Some differences are expected: a draft disappears once its annotator submits
the task, and opening a submitted annotation rewrites its bookkeeping fields
(`updated_at`, `updated_by`, `lead_time`) without touching `result`. Both are
printed but only a lost task, a lost annotation or a changed `result` or task
`data` fails the run.
"""

import argparse
import json
from pathlib import Path

from backup_label_studio import BACKUP_DIR


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def by_id(tasks: list[dict], key: str) -> dict[int, dict]:
    return {item["id"]: item for task in tasks for item in task.get(key, [])}


def compare(old: list[dict], new: list[dict]) -> tuple[list[str], list[str]]:
    """(problems, notes) for one project file, old backup against the latest."""
    problems, notes = [], []
    new_tasks = {task["id"]: task for task in new}
    for task in old:
        if task["id"] not in new_tasks:
            problems.append(f"task {task['id']} missing")
        elif task["data"] != new_tasks[task["id"]]["data"]:
            problems.append(f"task {task['id']} data changed")

    new_annotations = by_id(new, "annotations")
    for ann_id, ann in by_id(old, "annotations").items():
        if ann_id not in new_annotations:
            problems.append(f"annotation {ann_id} missing")
            continue
        changed = sorted(k for k in ann if ann[k] != new_annotations[ann_id].get(k))
        if "result" in changed:
            problems.append(f"annotation {ann_id} result changed")
        elif changed:
            notes.append(f"annotation {ann_id} changed {', '.join(changed)}")

    new_drafts = by_id(new, "drafts")
    for draft_id, draft in by_id(old, "drafts").items():
        if draft_id not in new_drafts:
            notes.append(f"draft {draft_id} (task {draft['task']}) gone")
    return problems, notes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=BACKUP_DIR,
                        help=f"folder the backups are kept in (default {BACKUP_DIR})")
    args = parser.parse_args()

    runs = sorted(p for p in args.dir.iterdir() if p.is_dir())
    if len(runs) < 2:
        raise SystemExit(f"nothing to compare: {len(runs)} backup(s) in {args.dir}")
    latest = runs[-1]
    print(f"latest: {latest.name}")

    failed = False
    for run in runs[:-1]:
        for path in sorted(run.glob("project_*.json")):
            latest_path = latest / path.name
            if not latest_path.exists():
                problems, notes = [f"{path.name} missing from the latest backup"], []
            else:
                problems, notes = compare(load(path), load(latest_path))
            status = "PROBLEM" if problems else "ok"
            print(f"{run.name} {path.name}: {status}")
            for line in problems + notes:
                print(f"  {line}")
            failed |= bool(problems)

    if failed:
        raise SystemExit("the latest backup does not contain every earlier one")


if __name__ == "__main__":
    main()
