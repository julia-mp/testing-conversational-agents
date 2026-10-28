"""Create the calibration projects on Label Studio from the exported files.

Reads what `export_label_studio.py` wrote and creates one project per agent.
Needs LABEL_STUDIO_URL and LABEL_STUDIO_API_KEY. Refuses to touch a project
whose title already exists: once annotation has started, the project holds the
only copy of the human labels.
"""

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = ROOT / "storage" / "label_studio"

TITLES = {
    "prisma": "Calibration - Prisma",
    "incident_investigator": "Calibration - Incident Investigator",
    "ledgercore": "Calibration - LedgerCore",
}
# 5 annotators plus the author's own pass over every task, made before the
# invites go out to catch problems; her annotations are left out of the agreement.
ANNOTATORS_PER_TASK = 6
# Every annotator labels every task, in the same order, with no way to leave a
# hole: the agreement statistics want a complete item x annotator matrix.
SETTINGS = {
    "maximum_annotations": ANNOTATORS_PER_TASK,
    "sampling": "Sequential sampling",
    "show_skip_button": False,
    "enable_empty_annotation": False,
    "show_collab_predictions": False,
}


class LabelStudio:
    def __init__(self) -> None:
        load_dotenv(ROOT / ".env")
        self.url = os.environ["LABEL_STUDIO_URL"].rstrip("/")
        # the key is a personal access token: a refresh token traded for a short-lived one
        self._auth = None
        access = self.call("POST", "/api/token/refresh", {"refresh": os.environ["LABEL_STUDIO_API_KEY"]})
        self._auth = f"Bearer {access['access']}"

    def call(self, method: str, path: str, body=None):
        headers = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "1"}
        if self._auth:
            headers["Authorization"] = self._auth
        request = urllib.request.Request(
            self.url + path, method=method, headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as e:
            raise SystemExit(f"{method} {path} -> {e.code}: {e.read().decode()[:500]}") from e
        return json.loads(text) if text.strip() else None


def push(client: LabelStudio, agent: str, existing: set[str]) -> None:
    title = TITLES[agent]
    if title in existing:
        print(f"{agent}: project '{title}' already exists, left untouched")
        return
    source = EXPORT_DIR / agent
    tasks = json.loads((source / "tasks.json").read_text(encoding="utf-8"))
    project = client.call("POST", "/api/projects", {
        "title": title,
        "label_config": (source / "config.xml").read_text(encoding="utf-8"),
        **SETTINGS,
    })
    imported = client.call("POST", f"/api/projects/{project['id']}/import", tasks)
    if imported["task_count"] != len(tasks):
        raise SystemExit(f"{agent}: imported {imported['task_count']} of {len(tasks)} tasks")
    print(f"{agent}: project {project['id']} '{title}', {len(tasks)} tasks, "
          f"{project['maximum_annotations']} annotations per task")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=list(TITLES), action="append",
                        help="agent to push; repeatable, default all")
    args = parser.parse_args()
    client = LabelStudio()
    existing = {p["title"] for p in client.call("GET", "/api/projects?page_size=1000")["results"]}
    for agent in args.agent or TITLES:
        push(client, agent, existing)


if __name__ == "__main__":
    main()
