"""Report annotation progress per annotator from the latest Label Studio backup.

For each calibration project: how many tasks each rostered annotator has
submitted, how many tasks all 5 have finished, and the change since the
previous backup. A task counts once per annotator however many annotations
they left on it; skipped (cancelled) annotations do not count. Annotations by
anyone off the roster are listed separately and never counted as progress.
"""

import argparse
import json
from pathlib import Path

from backup_label_studio import BACKUP_DIR

# Label Studio project id -> (name, user ids of its 5 annotators); who is left
# out and why is on ROSTER in consolidate_annotations.py.
PROJECTS = {
    6: ("LedgerCore", [2, 7, 14, 3, 13]),
    7: ("Prisma", [4, 5, 8, 10, 9]),
    8: ("Incident", [2, 12, 6, 15, 3]),
}


def progress(path: Path, roster: list[int]) -> dict:
    tasks = json.loads(path.read_text(encoding="utf-8"))
    done = {user: set() for user in roster}
    off_roster: dict[int, int] = {}
    for task in tasks:
        for ann in task.get("annotations", []):
            if ann.get("was_cancelled"):
                continue
            user = ann["completed_by"]
            if user in done:
                done[user].add(task["id"])
            else:
                off_roster[user] = off_roster.get(user, 0) + 1
    complete = set.intersection(*done.values()) if done else set()
    return {
        "n_tasks": len(tasks),
        "done": {user: len(ids) for user, ids in done.items()},
        "complete": len(complete),
        "off_roster": off_roster,
    }


def delta(new: int, old: int | None) -> str:
    if old is None or new == old:
        return ""
    return f" ({new - old:+d})"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=BACKUP_DIR,
                        help=f"folder the backups are kept in (default {BACKUP_DIR})")
    args = parser.parse_args()

    runs = sorted(p for p in args.dir.iterdir() if p.is_dir())
    if not runs:
        raise SystemExit(f"no backups in {args.dir}")
    latest = runs[-1]
    previous = runs[-2] if len(runs) > 1 else None
    print(f"latest: {latest.name}" + (f"  (changes vs {previous.name})" if previous else ""))

    for project_id, (name, roster) in PROJECTS.items():
        path = latest / f"project_{project_id}.json"
        if not path.exists():
            print(f"\n{name} (project {project_id}): missing from the backup")
            continue
        now = progress(path, roster)
        old_path = previous / path.name if previous else None
        before = progress(old_path, roster) if old_path and old_path.exists() else None

        n = now["n_tasks"]
        print(f"\n{name} (project {project_id}): {n} tasks, "
              f"{now['complete']}/{n} done by all 5"
              + delta(now["complete"], before and before["complete"]))
        for user in roster:
            count = now["done"][user]
            left = f"{n - count} left" if count < n else "finished"
            print(f"  u{user:<4} {count:>4}/{n}  {left:<10}"
                  + delta(count, before and before["done"][user]))
        if now["off_roster"]:
            stray = ", ".join(f"u{u}: {c}" for u, c in sorted(now["off_roster"].items()))
            print(f"  off roster (not counted): {stray}")


if __name__ == "__main__":
    main()
