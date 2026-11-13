"""Descriptive profile of the prisma baseline prompt across the six models.

Reads storage/metrics/model_prisma/runs.jsonl (baseline prompt x 6 models x 32
cases x 3 runs) and the case YAMLs; writes markdown tables to
storage/analysis/prisma/baseline_<set>.md. Sets: `all` (the six models, the
reference for the model experiment) and one file per prompt-experiment anchor
(`sonnet5`, `luna`), the reference for each anchor's prompt comparisons. The
anchors are profiled separately, never pooled: prompt versions are only ever
compared with baseline on the same anchor. The anchors' baseline cells in
prompt_prisma are these same runs (shared at consolidation). No p-values: everything here is
descriptive (results_exploration_plan.md, ground rule 2).

"Passed" is the as-run verdict (pass or warn). The no-caveat reading counts a
run as passed when every failed gate is an mcq:caveat_* check, since that judge
is exploratory (CLAUDE.md, 2026-11-03).
"""

from __future__ import annotations

import collections
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "storage/metrics/model_prisma/runs.jsonl"
CASES = ROOT / "agents/prisma/cases"
OUT_DIR = ROOT / "storage/analysis/prisma"

MODELS = [  # strong / small per family
    ("claude-sonnet-5", "sonnet5"),
    ("claude-haiku-5-5", "haiku55"),
    ("gpt-6-sol", "sol"),
    ("gpt-6-luna", "luna"),
    ("qwen/qwen3.8-2.4t-a95b", "a95b"),
    ("qwen/qwen3.8-27b", "27b"),
]
SETS = {"all": MODELS, "sonnet5": [MODELS[0]], "luna": [MODELS[3]]}


def is_caveat(check: str) -> bool:
    return check.startswith("mcq:caveat_")


def load():
    runs = [json.loads(line) for line in RUNS.open()]
    meta = {}
    for f in sorted(CASES.glob("pr_*.yaml")):
        d = yaml.safe_load(f.open())
        m = d["metadata"]
        meta[d["id"]] = {
            "category": d["category"],
            "difficulty": d["difficulty"],
            "length": m.get("dossier_length"),
            "interaction": m.get("interaction"),
            "design": m.get("study_design"),
            "direction": m.get("direction"),
        }
    for r in runs:
        r["passed_nocav"] = r["passed"] or all(is_caveat(c) for c in r["failed_check_names"])
    return runs, meta


def rate(rs, key="passed"):
    return sum(r[key] for r in rs) / len(rs) if rs else float("nan")


def cell_kind(cs):
    s = sum(cs)
    return "pass" if s == len(cs) else "fail" if s == 0 else "mixed"


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(x) for x in row) + " |" for row in rows]
    return "\n".join(out)


def profile(models, runs, meta, title, out):
    runs = [r for r in runs if r["model"] in {m for m, _ in models}]
    MODELS = models  # noqa: N806 - the sections below iterate the chosen set
    by_cell = collections.defaultdict(list)
    for r in runs:
        by_cell[(r["case_id"], r["model"])].append(r)
    cases = sorted({r["case_id"] for r in runs}, key=lambda c: (rate([r for r in runs if r["case_id"] == c]), c))
    sections = []

    # 1. overview per model
    rows = []
    for m, short in MODELS:
        rs = [r for r in runs if r["model"] == m]
        kinds = collections.Counter(cell_kind([r["passed"] for r in by_cell[(c, m)]]) for c in cases)
        rows.append([short, f"{rate(rs):.3f}", f"{rate(rs, 'passed_nocav'):.3f}",
                     kinds["pass"], kinds["mixed"], kinds["fail"]])
    sections.append("## 1. Per model (baseline prompt)\n\n" + md_table(
        ["model", "pass rate", "pass rate (no caveat)", "cells all-pass", "mixed", "all-fail"], rows))

    # 2. case x model matrix of passes out of 3
    rows = []
    for c in cases:
        cells = [by_cell[(c, m)] for m, _ in MODELS]
        counts = [sum(r["passed"] for r in cell) for cell in cells]
        n_mixed = sum(0 < k < 3 for k in counts)
        fails = collections.Counter(n for cell in cells for r in cell for n in r["failed_check_names"])
        top = ", ".join(f"{n} ({k})" for n, k in fails.most_common(3))
        mt = meta[c]
        rows.append([c, mt["category"], mt["length"], mt["interaction"], *counts,
                     f"{sum(counts)}/{3 * len(MODELS)}", n_mixed, top])
    sections.append(
        "## 2. Case x model (passes out of 3; cases sorted by pass rate)\n\n"
        + md_table(["case", "category", "length", "turns", *[s for _, s in MODELS],
                    "total", "mixed cells", "top failed checks (runs)"], rows))

    # 3. breakdowns by case attribute
    for attr in ["category", "difficulty", "length", "interaction", "design", "direction"]:
        groups = collections.defaultdict(list)
        for r in runs:
            groups[meta[r["case_id"]][attr]].append(r)
        rows = []
        for g, rs in sorted(groups.items(), key=lambda kv: rate(kv[1])):
            gcases = {r["case_id"] for r in rs}
            cellk = [cell_kind([r["passed"] for r in by_cell[(c, m)]]) for c in gcases for m, _ in MODELS]
            rows.append([g, len(gcases), f"{rate(rs):.3f}", f"{rate(rs, 'passed_nocav'):.3f}",
                         f"{cellk.count('mixed') / len(cellk):.2f}"])
        sections.append(f"## 3.{attr}\n\n" + md_table(
            [attr, "cases", "pass rate", "no caveat", "share of mixed cells"], rows))

    # 4. failing checks overall: which gates fail, judge vs deterministic
    fails = collections.Counter(n for r in runs for n in r["failed_check_names"])
    fam = collections.Counter()
    for n, k in fails.items():
        fam["judge: checkeval" if n.startswith("checkeval:") else
            "judge: mcq caveat (exploratory)" if is_caveat(n) else
            "judge: mcq other" if n.startswith("mcq:") else "deterministic"] += k
    sections.append("## 4. Failed gates (counted per run x check)\n\n"
                    + md_table(["family", "failures"], sorted(fam.items(), key=lambda kv: -kv[1]))
                    + "\n\n" + md_table(["check", "failures", "cases"],
                                        [[n, k, len({r['case_id'] for r in runs if n in r['failed_check_names']})]
                                         for n, k in fails.most_common(25)]))

    # 5. soft warnings (non-gating)
    warns = collections.Counter(w for r in runs for w in r["warning_names"])
    sections.append("## 5. Warnings (non-gating)\n\n" + md_table(["warning", "runs"], warns.most_common()))

    # 6. sole-failure runs: how many failing runs fail on a single check
    failing = [r for r in runs if not r["passed"]]
    single = collections.Counter(len(r["failed_check_names"]) for r in failing)
    sections.append("## 6. Number of failed gates per failing run\n\n"
                    + md_table(["failed gates", "runs"], sorted(single.items())))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Prisma baseline profile: {title}\n\n" + "\n\n".join(sections) + "\n")
    print(out)


def main():
    runs, meta = load()
    for name, models in SETS.items():
        title = ", ".join(s for _, s in models) + f" x 32 cases x 3 runs"
        profile(models, runs, meta, title, OUT_DIR / f"baseline_{name}.md")


if __name__ == "__main__":
    main()
