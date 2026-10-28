"""Back up every Label Studio project's annotations to this machine.

The server's SQLite file is the only copy of the human labels. Each run saves
one timestamped folder with a full JSON export per project, and never
overwrites an earlier one. Needs LABEL_STUDIO_URL and LABEL_STUDIO_API_KEY.

Backups are committed, so annotator emails are replaced by their numeric user
id before saving. Label Studio writes them only into each task's drafts, as
`user` and `created_username` ("email, id"); annotations already carry the id.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from push_label_studio import EXPORT_DIR, LabelStudio

BACKUP_DIR = EXPORT_DIR / "backups"


def count_annotations(tasks: list[dict]) -> int:
    return sum(len(task.get("annotations", [])) for task in tasks)


def strip_emails(tasks: list[dict]) -> None:
    for task in tasks:
        for draft in task.get("drafts", []):
            user_id = int(draft["created_username"].rsplit(", ", 1)[1])
            draft["user"] = draft["created_username"] = user_id


def previous_counts(out_dir: Path) -> dict[str, int]:
    """Annotations per project file in the latest earlier backup."""
    runs = sorted(p for p in out_dir.iterdir() if p.is_dir()) if out_dir.exists() else []
    if not runs:
        return {}
    return {
        path.name: count_annotations(json.loads(path.read_text(encoding="utf-8")))
        for path in runs[-1].glob("project_*.json")
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=BACKUP_DIR,
                        help=f"folder the backups are kept in (default {BACKUP_DIR})")
    args = parser.parse_args()

    client = LabelStudio()
    before = previous_counts(args.out)
    run_dir = args.out / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    run_dir.mkdir(parents=True)

    projects = client.call("GET", "/api/projects?page_size=1000")["results"]
    shrunk = []
    for project in sorted(projects, key=lambda p: p["id"]):
        tasks = client.call(
            "GET", f"/api/projects/{project['id']}/export?exportType=JSON&download_all_tasks=true"
        )
        strip_emails(tasks)
        name = f"project_{project['id']}.json"
        (run_dir / name).write_text(json.dumps(tasks, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
        annotations = count_annotations(tasks)
        print(f"{project['title']}: {len(tasks)} tasks, {annotations} annotations")
        if annotations < before.get(name, 0):
            shrunk.append(f"{project['title']}: {before[name]} -> {annotations}")
    for name in sorted(set(before) - {f"project_{p['id']}.json" for p in projects}):
        shrunk.append(f"{name}: in the last backup, gone from the server")

    print(f"saved to {run_dir}")
    if shrunk:
        # labels only ever accumulate, so a drop means something was deleted
        raise SystemExit("WARNING - annotations were lost since the last backup:\n  "
                         + "\n  ".join(shrunk))


if __name__ == "__main__":
    main()
