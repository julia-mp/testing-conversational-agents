"""Descriptive profile of the incident_investigator baseline prompt across the six models.

Reads storage/metrics/model_incident/{runs.jsonl,configs.csv,cells.csv} (baseline prompt x 6
models x 24 cases x 3 runs) and the case YAMLs; writes markdown tables to
storage/analysis/incident/baseline_<set>.md. Sets: `all` (the six models, the reference for the
model experiment) and one file per prompt-experiment anchor (`sonnet5`, `luna`), the reference
for each anchor's prompt comparisons. The anchors are profiled separately, never pooled. Their
baseline cells in prompt_incident are these same runs (checked by `check_anchor_sharing`). No
p-values: everything here is descriptive.

Pass^k is the per-cell C(c, k) / C(n, k) averaged over cells, recomputed here and asserted
against configs.csv so the tables cannot drift from the metrics phase.

Measures and sensitivity readings are defined in docs/results_incident.md (§0) before they were
computed; the definitions there are the reference, the code follows them.
"""

from __future__ import annotations

import collections
import csv
import json
import re
from math import comb
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
METRICS = ROOT / "storage/metrics/model_incident"
PROMPT_RUNS = ROOT / "storage/metrics/prompt_incident/runs.jsonl"
CASES = ROOT / "agents/incident_investigator/cases"
OUT_DIR = ROOT / "storage/analysis/incident"

MODELS = [  # strong / small per family
    ("claude-sonnet-5", "sonnet5"),
    ("claude-haiku-5-5", "haiku55"),
    ("gpt-6-sol", "sol"),
    ("gpt-6-luna", "luna"),
    ("qwen/qwen3.8-2.4t-a95b", "a95b"),
    ("qwen/qwen3.8-27b", "27b"),
]
SETS = {"all": MODELS, "sonnet5": [MODELS[0]], "luna": [MODELS[3]]}
N_RUNS = 3

SENS = ["ii_003_any_field", "ii_503_logrow", "ii_402_no_incident", "ruled_out_none"]


def is_tool(check: str) -> bool:
    return check.startswith(("tool_required:", "tool_one_of:"))


def family(check: str) -> str:
    if is_tool(check):
        return "tool oracle"
    if check.startswith("checkeval:"):
        return "judge: checkeval"
    if check.startswith("mcq:"):
        return "judge: mcq"
    if check.startswith(("must_contain_in", "must_not_contain_in", "must_not_assert", "required_fact")):
        return "text: field content"
    if check.startswith("format_"):
        return "format"
    if check.startswith("length_"):
        return "length"
    return "other"


def section(text: str, name: str) -> str:
    """Body of `name:` up to the next `field:` header line."""
    m = re.search(rf"(?im)^\W*{name}\W*:(.*?)(?=^\W*[a-z_]+\W*:\s*$|^\W*[a-z_]+\W*:\s|\Z)", text, re.S)
    return m.group(1).strip() if m else ""


def must_contain_terms(check: str) -> list[str]:
    return check.split("]:", 1)[1].split("|")


def sens_ignored(r: dict, check: str, reading: str) -> bool:
    """True when `reading` (docs/results_incident.md §0.3) does not count this failed check."""
    case = r["case_id"]
    if reading == "ii_003_any_field":
        return (case == "ii_003" and check.startswith("must_contain_in[root_cause]")
                and any(t.lower() in r["response"].lower() for t in must_contain_terms(check)))
    if reading == "ii_503_logrow":
        return case == "ii_503" and check == "tool_required:search_logs"
    if reading == "ii_402_no_incident":
        return case == "ii_402" and check == "tool_required:get_incident"
    if reading == "ruled_out_none":
        body = section(r["response"], "ruled_out").lower().strip(" -*.\n")
        return check == "mcq:general_ruled_out_justification" and body.startswith("none")
    raise ValueError(reading)


def load():
    runs = [json.loads(line) for line in (METRICS / "runs.jsonl").open()]
    meta, path = {}, {}
    for f in sorted(CASES.glob("ii_*.yaml")):
        d = yaml.safe_load(f.open())
        m = d["metadata"]
        meta[d["id"]] = {
            "scenario": m["scenario"],
            "difficulty": d["difficulty"],
            "request_type": m["request_type"],
            "turns": "multi" if "multi_turn" in (m.get("flags") or []) else "single",
            "audience": m.get("audience"),
        }
    for r in runs:
        assert r["category"] == meta[r["case_id"]]["scenario"]
        r["n_required"] = sum(is_tool(c) for c in r["checks"])
        r["tool_fail"] = any(is_tool(c) for c in r["failed_check_names"])
        r["n_extra"] = sum(w.startswith("extra_tool_call:") for w in r["warning_names"])
        for s in SENS:
            r[f"sens_{s}"] = r["passed"] or all(sens_ignored(r, c, s) for c in r["failed_check_names"])
        r["sens_all"] = r["passed"] or all(any(sens_ignored(r, c, s) for s in SENS)
                                           for c in r["failed_check_names"])
    for r in runs:  # required path size is a property of the case: same on every run
        path.setdefault(r["case_id"], r["n_required"])
        assert path[r["case_id"]] == r["n_required"]
    return runs, meta, path


def check_anchor_sharing(runs):
    base = {(r["model"], r["case_id"], r["run_number"]): r for r in runs}
    n = 0
    for line in PROMPT_RUNS.open():
        p = json.loads(line)
        if p["prompt"] != "baseline":
            continue
        b = base[(p["model"], p["case_id"], p["run_number"])]
        assert (p["passed"], p["failed_check_names"], p["response"]) == \
               (b["passed"], b["failed_check_names"], b["response"])
        n += 1
    return n


def rate(rs, key="passed"):
    return sum(r[key] for r in rs) / len(rs) if rs else float("nan")


def mean(xs):
    xs = [x for x in xs if x is not None and x == x]
    return sum(xs) / len(xs) if xs else float("nan")


def pass_hat(cells, k, key="passed"):
    return mean([comb(sum(r[key] for r in c), k) / comb(len(c), k) for c in cells])


def pass_at(cells, k, key="passed"):
    return mean([1 - comb(len(c) - sum(r[key] for r in c), k) / comb(len(c), k) for c in cells])


def cell_kind(cs):
    s = sum(cs)
    return "pass" if s == len(cs) else "fail" if s == 0 else "mixed"


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(x) for x in row) + " |" for row in rows]
    return "\n".join(out)


def f3(x):
    return f"{x:.3f}"


def profile(models, runs, meta, path, configs, cells_csv, title, out):
    names = {m for m, _ in models}
    runs = [r for r in runs if r["model"] in names]
    by_cell = collections.defaultdict(list)
    for r in runs:
        by_cell[(r["case_id"], r["model"])].append(r)
    cases = sorted({r["case_id"] for r in runs},
                   key=lambda c: (rate([r for r in runs if r["case_id"] == c]), c))
    sections = []

    # 1. overview per model
    rows = []
    for m, short in models:
        cl = [by_cell[(c, m)] for c in cases]
        rs = [r for c in cl for r in c]
        p1, p2, p3 = pass_hat(cl, 1), pass_hat(cl, 2), pass_hat(cl, 3)
        cfg = configs[m]
        for mine, theirs in [(p1, "pass_rate"), (p2, "pass_hat_2"), (p3, "pass_hat_3"),
                             (pass_at(cl, 3), "pass_at_3")]:
            assert abs(mine - float(cfg[theirs])) < 1e-9, (short, theirs)
        kinds = collections.Counter(cell_kind([r["passed"] for r in c]) for c in cl)
        assert (kinds["pass"], kinds["mixed"], kinds["fail"]) == \
               (int(cfg["cells_all_pass"]), int(cfg["cells_mixed"]), int(cfg["cells_all_fail"]))
        rows.append([short, f3(p1), f3(pass_at(cl, 3)), f3(p2), f3(p3), f3(p1 - p3),
                     kinds["pass"], kinds["mixed"], kinds["fail"],
                     f3(rate(rs, "sens_all")), f3(pass_hat(cl, 2, "sens_all"))])
    sections.append("## 1. Per model (baseline prompt)\n\n" + md_table(
        ["model", "pass@1", "pass@3", "pass^2", "pass^3", "reliability gap", "cells all-pass",
         "mixed", "all-fail", "pass@1 sens.", "pass^2 sens."], rows)
        + "\n\npass^3 = all-pass cells / 24 (not independent). sens. = every reading of §0.3 "
          "combined.")

    # 1b. each sensitivity reading on its own
    rows = []
    for m, short in models:
        cl = [by_cell[(c, m)] for c in cases]
        rows.append([short, f3(pass_hat(cl, 2))]
                    + [f3(pass_hat(cl, 2, f"sens_{s}")) for s in SENS] + [f3(pass_hat(cl, 2, "sens_all"))])
    sections.append("## 1b. pass^2 under each sensitivity reading\n\n" + md_table(
        ["model", "as run", *SENS, "all"], rows))

    # 2. case x model matrix
    rows = []
    for c in cases:
        cl = [by_cell[(c, m)] for m, _ in models]
        counts = [sum(r["passed"] for r in cell) for cell in cl]
        fails = collections.Counter(n for cell in cl for r in cell for n in r["failed_check_names"])
        top = ", ".join(f"{n[:60]} ({k})" for n, k in fails.most_common(3))
        mt = meta[c]
        rows.append([c, mt["scenario"], mt["request_type"], mt["turns"], path[c], *counts,
                     f"{sum(counts)}/{N_RUNS * len(models)}", sum(0 < k < 3 for k in counts), top])
    sections.append("## 2. Case x model (passes out of 3; cases sorted by pass rate)\n\n" + md_table(
        ["case", "scenario", "request", "turns", "req. path", *[s for _, s in models], "total",
         "mixed cells", "top failed checks (runs)"], rows))

    # 3. breakdowns by case attribute
    for attr in ["scenario", "difficulty", "request_type", "turns", "audience"]:
        groups = collections.defaultdict(list)
        for r in runs:
            groups[meta[r["case_id"]][attr]].append(r)
        rows = []
        for g, rs in sorted(groups.items(), key=lambda kv: rate(kv[1])):
            gcases = sorted({r["case_id"] for r in rs})
            cellk = [cell_kind([r["passed"] for r in by_cell[(c, m)]]) for c in gcases for m, _ in models]
            rows.append([g, len(gcases), f3(rate(rs)), f3(rate(rs, "sens_all")),
                         f"{cellk.count('mixed') / len(cellk):.2f}", ", ".join(gcases)])
        sections.append(f"## 3.{attr}\n\n" + md_table(
            [attr, "cases", "pass rate", "sens.", "share of mixed cells", "case ids"], rows))

    # 4. failing checks: family per model, then the top checks
    fams = ["tool oracle", "text: field content", "format", "length", "judge: checkeval", "judge: mcq", "other"]
    rows = []
    for m, short in models:
        fc = collections.Counter(family(n) for r in runs if r["model"] == m for n in r["failed_check_names"])
        rows.append([short, *[fc[f] for f in fams], sum(fc.values())])
    fc = collections.Counter(family(n) for r in runs for n in r["failed_check_names"])
    rows.append(["total", *[fc[f] for f in fams], sum(fc.values())])
    fails = collections.Counter(n for r in runs for n in r["failed_check_names"])
    sections.append(
        "## 4. Failed gates (counted per run x check)\n\n" + md_table(["model", *fams, "total"], rows)
        + "\n\n" + md_table(["check", "failures", "cases", "models"],
                            [[n[:80], k, ", ".join(sorted({r['case_id'] for r in runs if n in r['failed_check_names']})),
                              ", ".join(s for m, s in models
                                        if any(n in r['failed_check_names'] for r in runs if r['model'] == m))]
                             for n, k in fails.most_common(30)]))

    # 5. failed gates per failing run, and runs whose only failures are tool-oracle ones
    failing = [r for r in runs if not r["passed"]]
    nfail = collections.Counter(len(r["failed_check_names"]) for r in failing)
    only_tool = sum(all(is_tool(c) for c in r["failed_check_names"]) for r in failing)
    any_tool = sum(r["tool_fail"] for r in failing)
    sections.append("## 5. Number of failed gates per failing run\n\n"
                    + md_table(["failed gates", "runs"], sorted(nfail.items()))
                    + f"\n\nFailing runs: {len(failing)}; with a tool-oracle failure: {any_tool}; "
                      f"failing on the tool oracle only: {only_tool}.")

    # 6. warnings (non-gating), grouped by prefix, then the non-tool ones in full
    warns = collections.Counter(w.split(":")[0] for r in runs for w in r["warning_names"])
    other = collections.Counter(w for r in runs for w in r["warning_names"] if not w.startswith("extra_tool_call"))
    sections.append("## 6. Warnings (non-gating)\n\n" + md_table(["warning kind", "count"], warns.most_common())
                    + "\n\n" + md_table(["warning (non-tool)", "runs"], other.most_common(15)))

    # 7. tool side per model
    rows = []
    for m, short in models:
        rs = [r for r in runs if r["model"] == m]
        orc = [r for r in rs if r["n_required"] > 0]
        cfg = configs[m]
        rows.append([
            short, f"{mean([r['n_tool_calls'] for r in rs]):.1f}",
            f"{mean([r['n_required'] for r in orc]):.1f}",
            f"{mean([r['n_tool_calls'] / r['n_required'] for r in orc]):.2f}",
            f"{mean([r['n_extra'] for r in rs]):.1f}",
            f"{mean([r['n_distinct_tools'] for r in rs]):.1f}",
            f"{mean([r['n_tool_turns'] for r in rs]):.1f}",
            f"{mean([r['mean_batch_size'] for r in rs]):.2f}",
            f"{mean([r['n_redundant_calls'] for r in rs]):.2f}",
            f"{mean([r['n_tool_errors'] for r in rs]):.2f}",
            f"{sum(r['tool_fail'] for r in orc)}/{len(orc)}",
            f"{float(cfg['tool_trace_stability_lcs']):.3f}",
            f"{float(cfg['tool_trace_stability_jaccard']):.3f}",
        ])
    sections.append("## 7. Tool side per model\n\n" + md_table(
        ["model", "calls/run", "req. path", "calls / req. path", "extra calls", "distinct tools",
         "tool turns", "calls per turn", "redundant", "tool errors", "runs failing tool oracle",
         "trace LCS", "trace Jaccard"], rows)
        + "\n\nreq. path and calls / req. path over the cases with a tool oracle "
          "(all but ii_002). Trace stability from configs.csv (mean over cells).")

    # 8. tool side per case: mean calls per model against the required path, mean LCS per model
    lcs = {(row["case_id"], row["model"]): row["tool_trace_stability_lcs"] for row in cells_csv}
    rows = []
    for c in sorted(cases):
        calls = [mean([r["n_tool_calls"] for r in by_cell[(c, m)]]) for m, _ in models]
        st = [lcs[(c, m)] for m, _ in models]
        rows.append([c, meta[c]["scenario"], path[c], *[f"{x:.1f}" for x in calls],
                     *[f"{float(x):.2f}" if x else "-" for x in st]])
    sections.append("## 8. Tool side per case (mean calls per run | trace LCS per cell)\n\n" + md_table(
        ["case", "scenario", "req. path", *[f"calls {s}" for _, s in models],
         *[f"LCS {s}" for _, s in models]], rows))

    # 9. does trace stability follow outcome consistency? mean LCS by cell kind
    rows = []
    for m, short in models:
        g = collections.defaultdict(list)
        for c in cases:
            v = lcs[(c, m)]
            if v:
                g[cell_kind([r["passed"] for r in by_cell[(c, m)]])].append(float(v))
        rows.append([short, *[f"{mean(g[k]):.3f} ({len(g[k])})" if g[k] else "-" for k in ("pass", "mixed", "fail")]])
    sections.append("## 9. Trace LCS by cell outcome (mean, cells in brackets)\n\n" + md_table(
        ["model", "all-pass", "mixed", "all-fail"], rows))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Incident baseline profile: {title}\n\n" + "\n\n".join(sections) + "\n")
    print(out)


def main():
    runs, meta, path = load()
    print("anchor baseline runs shared with prompt_incident:", check_anchor_sharing(runs))
    configs = {row["model"]: row for row in csv.DictReader((METRICS / "configs.csv").open())}
    cells_csv = list(csv.DictReader((METRICS / "cells.csv").open()))
    for name, models in SETS.items():
        title = ", ".join(s for _, s in models) + " x 24 cases x 3 runs"
        profile(models, runs, meta, path, configs, cells_csv, title, OUT_DIR / f"baseline_{name}.md")


if __name__ == "__main__":
    main()
