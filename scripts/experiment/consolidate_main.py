"""Merge the main-experiment raw runs into one file per experiment.

The main grid was generated in several passes, so no single raw file holds a
whole experiment. Each output in `storage/consolidated/` is assembled from a
declared list of sources, under three rules:

* KEEP filters a base file to the versions that belong to the experiment. The
  Haiku 4.5 cells of model_prisma and model_ledgercore were superseded by the
  Haiku 5.5 reruns; their rows stay in `storage/raw/` and are never merged.
* REPLACE swaps whole (version, case) cells. A replacement file redraws every
  run of a cell, so the old cell is dropped entirely rather than patched.
* ANCHORS join the baseline cells of the two prompt-experiment anchor models
  from the model experiment, so each prompt experiment carries its own baseline.

Rows are copied unchanged; their `experiment` field keeps naming the run that
generated them, which is the provenance record of the merge.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "storage" / "raw"
OUT = ROOT / "storage" / "consolidated"

RUNS_PER_CELL = 3

# Baseline anchors of the prompt experiments (model-grid decision, 2026-10-15)
ANCHOR_MODELS = ("sonnet5", "gpt6_luna")

MODEL_SOURCES = {
    "model_prisma": {
        "base": [
            ("model_prisma_20261015_202711", ["pr_baseline_sonnet5", "pr_baseline_gpt6_sol", "pr_baseline_gpt6_luna"]),
            ("model_prisma_haiku55_20261018_222114", None),
            ("model_prisma_qwen_20261019_184507", None),
        ],
        "replace": [],
    },
    "model_ledgercore": {
        "base": [
            ("model_ledgercore_20261017_183040", ["lc_baseline_sonnet5", "lc_baseline_gpt6_sol", "lc_baseline_gpt6_luna"]),
            ("model_ledgercore_haiku55_20261018_220417", None),
            ("model_ledgercore_qwen_20261019_204433", None),
        ],
        "replace": ["model_ledgercore_qwen_ratefix_20261019_223726"],
    },
    "model_incident": {
        "base": [
            ("model_incident_20261018_202022", None),
            ("model_incident_qwen_20261020_090639", None),
        ],
        "replace": [],
    },
}

PROMPT_SOURCES = {
    "prompt_prisma": {
        "base": [("prompt_prisma_20261015_212510", None)],
        "replace": [
            "prompt_prisma_capfix_house_voice_20261019_182723",
            "prompt_prisma_capfix_engagement_push_20261019_183421",
        ],
        "anchors_from": "model_prisma",
    },
    "prompt_ledgercore": {
        "base": [("prompt_ledgercore_20261017_193134", None)],
        "replace": ["prompt_ledgercore_capfix_20261019_183538"],
        "anchors_from": "model_ledgercore",
    },
    "prompt_incident": {
        "base": [("prompt_incident_20261018_181039", None)],
        "replace": [],
        "anchors_from": "model_incident",
    },
}


def load(stem: str) -> list[dict]:
    path = RAW / f"{stem}.jsonl"
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def cell(row: dict) -> tuple[str, str]:
    return row["version"], row["case_id"]


def merge(name: str, spec: dict, extra: list[dict] = ()) -> list[dict]:
    rows: list[dict] = []
    for stem, keep in spec["base"]:
        source = load(stem)
        if keep is not None:
            unknown = set(keep) - {r["version"] for r in source}
            if unknown:
                sys.exit(f"{name}: {stem} has no rows for {sorted(unknown)}")
            source = [r for r in source if r["version"] in keep]
        clash = {cell(r) for r in source} & {cell(r) for r in rows}
        if clash:
            sys.exit(f"{name}: {stem} repeats {len(clash)} cells, e.g. {sorted(clash)[0]}")
        rows.extend(source)

    clash = {cell(r) for r in extra} & {cell(r) for r in rows}
    if clash:
        sys.exit(f"{name}: anchor cells already present, e.g. {sorted(clash)[0]}")
    rows.extend(extra)

    for stem in spec["replace"]:
        patch = load(stem)
        targets = {cell(r) for r in patch}
        missing = targets - {cell(r) for r in rows}
        if missing:
            sys.exit(f"{name}: {stem} replaces cells not in the base: {sorted(missing)}")
        dropped = sum(1 for r in rows if cell(r) in targets)
        rows = [r for r in rows if cell(r) not in targets] + patch
        print(f"  replace {stem}: {len(targets)} cells, {dropped} rows out, {len(patch)} in")

    return rows


def check(name: str, rows: list[dict]) -> None:
    counts = Counter(cell(r) for r in rows)
    bad = {c: n for c, n in counts.items() if n != RUNS_PER_CELL}
    if bad:
        sys.exit(f"{name}: cells without {RUNS_PER_CELL} runs: {bad}")
    runs = Counter((cell(r), r["run_number"]) for r in rows)
    dupes = [k for k, n in runs.items() if n > 1]
    if dupes:
        sys.exit(f"{name}: repeated run numbers, e.g. {dupes[0]}")

    versions = Counter(r["version"] for r in rows)
    cases = {r["case_id"] for r in rows}
    print(f"  {len(rows)} rows = {len(versions)} versions x {len(cases)} cases x {RUNS_PER_CELL}")
    for version, n in sorted(versions.items()):
        print(f"    {version}: {n}")
    errors = [r for r in rows if r.get("error")]
    for r in errors:
        print(f"    error kept: {r['version']} {r['case_id']} r{r['run_number']} "
              f"{r.get('error_kind')}: {str(r['error'])[:80]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="write storage/consolidated/*.jsonl")
    args = parser.parse_args()

    merged: dict[str, list[dict]] = {}
    for name, spec in MODEL_SOURCES.items():
        print(name)
        merged[name] = merge(name, spec)
        check(name, merged[name])

    for name, spec in PROMPT_SOURCES.items():
        print(name)
        anchors = [
            r for r in merged[spec["anchors_from"]]
            if r["version"].split("_baseline_")[-1] in ANCHOR_MODELS
            and "_baseline_" in r["version"]
        ]
        print(f"  anchors from {spec['anchors_from']}: {len(anchors)} rows")
        merged[name] = merge(name, spec, anchors)
        check(name, merged[name])

    if not args.write:
        print("\nchecks passed; rerun with --write to save")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in merged.items():
        rows.sort(key=lambda r: (r["version"], r["case_id"], r["run_number"]))
        path = OUT / f"{name}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
