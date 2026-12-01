"""Artifact writers for the metrics phase.

Three shapes, because the data has three shapes:

* `runs.jsonl` - the per-run table, which has list- and dict-valued columns
  (tool_sequence, failed_check_names) that a CSV cannot hold.
* `cells.csv` / `configs.csv` - flat and wide, for notebooks.
* `breakdowns.json` / `_meta.json` - nested structures and provenance.

NaN is written as an empty field in CSV and as null in JSON. Both read back as
missing rather than as a number.
"""

import csv
import hashlib
import json
from datetime import datetime
from math import isnan
from pathlib import Path

# Stable leading columns so a table opens with its identity.
_LEADING = (
    "version", "model", "prompt", "case_id", "run_number",
    "category", "difficulty", "n", "c",
)


def _is_nan(value) -> bool:
    return isinstance(value, float) and isnan(value)


def _clean_for_json(value):
    if isinstance(value, dict):
        return {k: _clean_for_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean_for_json(v) for v in value]
    return None if _is_nan(value) else value


def _columns(rows: list[dict]) -> list[str]:
    """Flat columns only, identity first. Nested values are dropped."""
    keys = {key for row in rows for key in row}
    flat = {
        key for key in keys
        if not any(isinstance(row.get(key), (list, dict)) for row in rows)
    }
    leading = [key for key in _LEADING if key in flat]
    return leading + sorted(flat - set(leading))


def read_jsonl(path: Path) -> list[dict]:
    """The rows of a JSONL file; [] if it does not exist yet (resumable stages)."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(_clean_for_json(row), ensure_ascii=False) + "\n")
    return path


def write_csv(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = _columns(rows)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: "" if row.get(key) is None or _is_nan(row.get(key))
                    else row.get(key)
                    for key in columns
                }
            )
    return path


def write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_clean_for_json(data), f, indent=2, ensure_ascii=False)
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _case_suite_digest(agent: str, root: Path) -> str | None:
    directory = root / "agents" / agent / "cases"
    if not directory.is_dir():
        return None
    digest = hashlib.sha256()
    for path in sorted(directory.glob("*.yaml")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def build_meta(
    config,
    n_runs: int,
    n_cells: int,
    n_configs: int,
    root: Path,
    embedding_model: str | None = None,
    embeddings: Path | None = None,
) -> dict:
    return {
        "experiment": config.name,
        "agent": config.agent,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        # None when the run skipped embeddings: the stability columns are then
        # absent, not zero.
        "embedding_model": embedding_model,
        "inputs": {
            "raw": {"path": str(config.raw), "sha256": _sha256(config.raw)},
            "processed": {
                "path": str(config.processed),
                "sha256": _sha256(config.processed),
            },
            "embeddings": None if embeddings is None else {
                "path": str(embeddings), "sha256": _sha256(embeddings),
            },
            "case_suite_sha256": _case_suite_digest(config.agent, root),
        },
        "runs_per_cell": config.runs_per_cell,
        "counts": {"runs": n_runs, "cells": n_cells, "configs": n_configs},
    }
