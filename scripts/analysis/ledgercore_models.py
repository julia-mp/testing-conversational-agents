"""LedgerCore model experiment: per-model characterization, the 9 planned pairs, family signature.

Usage: .venv/bin/python scripts/analysis/ledgercore_models.py

Reads storage/metrics/model_ledgercore/{runs.jsonl,configs.csv,comparisons.csv,version_pairs.csv}
and experiments/comparisons.yaml; writes storage/analysis/ledgercore/models.md. Descriptive only:
significance is copied from comparisons.csv. Measures are defined in docs/results_ledgercore.md
§5.0 before they were computed. Qwen cost comes from the run log (QWEN_COST in ledgercore_baseline).
"""

from __future__ import annotations

import collections
import csv
from pathlib import Path

import yaml

from ledgercore_baseline import (QWEN_COST, cell_kind, load, md_table, mean, pass_at, pass_hat)

ROOT = Path(__file__).resolve().parents[2]
METRICS = ROOT / "storage/metrics/model_ledgercore"
OUT = ROOT / "storage/analysis/ledgercore/models.md"
ORDER = ["sonnet5", "haiku55", "gpt6_sol", "gpt6_luna", "qwen38_a95b", "qwen38_27b"]
FAMILY = {"sonnet5": "Claude", "haiku55": "Claude", "gpt6_sol": "GPT", "gpt6_luna": "GPT",
          "qwen38_a95b": "Qwen", "qwen38_27b": "Qwen"}
STATIC = {"static: rules 1-6", "static: rules 7-9", "static: py3.7"}
FAMS = ["unit tests", "format", "no response", "static: rules 1-6", "static: rules 7-9",
        "text rules", "checkeval (n.a.)"]
FORMAT_CASES = ["lc_501", "lc_502", "lc_503"]


def short(version: str) -> str:
    return version.removeprefix("lc_baseline_")


def conflict(r):
    if r["passed"]:
        return "passes"
    fs = set(r["families"])
    return "envelope" if "format" in fs else "rule 2" if "unit tests" in fs else "other"


def main():
    runs, _meta = load()
    for r in runs:
        r["key"] = short(r["version"])
        r["task_only"] = r["passed"] or all(f in STATIC for f in r["families"])
    cfg = {short(r["version"]): r for r in csv.DictReader((METRICS / "configs.csv").open())}
    comps = list(csv.DictReader((METRICS / "comparisons.csv").open()))
    sims = {frozenset((short(r["version_a"]), short(r["version_b"]))): float(r["cross_version_similarity"])
            for r in csv.DictReader((METRICS / "version_pairs.csv").open())}
    plan = yaml.safe_load((ROOT / "experiments/comparisons.yaml").open())
    pairs = [("within", *p) for p in plan["within_family"]] + [("cross", *p) for p in plan["cross_family"]]
    model_of = {short(r["version"]): r["model"] for r in runs}
    by = collections.defaultdict(list)
    cells = {m: collections.defaultdict(list) for m in ORDER}
    for r in runs:
        by[r["key"]].append(r)
        cells[r["key"]][r["case_id"]].append(r)
    cost = {m: QWEN_COST.get(model_of[m]) or float(cfg[m]["cost_usd_total"]) for m in ORDER}
    p2 = {m: pass_hat(list(cells[m].values()), 2) for m in ORDER}
    out = ["# LedgerCore model experiment (baseline prompt x 6 models)\n"]

    # 1. per model
    rows = []
    for m in ORDER:
        rs, cl = by[m], list(cells[m].values())
        c = cfg[m]
        assert abs(p2[m] - float(c["pass_hat_2"])) < 1e-9
        k = collections.Counter(cell_kind([r["passed"] for r in x]) for x in cl)
        fr = collections.Counter(f for r in rs if not r["passed"] for f in set(r["families"]))
        npass = sum(r["passed"] for r in rs)
        rows.append({
            "family / tier": f"{FAMILY[m]} / {'strong' if m in ('sonnet5', 'gpt6_sol', 'qwen38_a95b') else 'small'}",
            "pass@1": f"{pass_hat(cl, 1):.3f}", "pass@3": f"{pass_at(cl, 3):.3f}",
            "pass^2": f"{p2[m]:.3f}", "pass^3": f"{pass_hat(cl, 3):.3f}",
            "cells all-pass/mixed/all-fail": f"{k['pass']}/{k['mixed']}/{k['fail']}",
            "pass^2 sens.": f"{pass_hat(cl, 2, 'sens_all'):.3f}",
            "pass^2 task-only": f"{pass_hat(cl, 2, 'task_only'):.3f}",
            "failing runs: " + " / ".join(FAMS): " / ".join(str(fr[f]) for f in FAMS),
            "words / explanation words / code lines": f"{mean(r['response_words'] for r in rs):.0f} / "
                                                      f"{mean(r['expl_words'] for r in rs):.0f} / "
                                                      f"{mean(r['code_lines'] for r in rs):.1f}",
            "semantic stability": f"{float(c['response_semantic_stability']):.3f}",
            "AST shape / equivalence": f"{float(c['ast_shape_similarity']):.3f} / {float(c['ast_equivalence_rate']):.3f}",
            "informativeness mcq (expl.)": f"{float(c['mcq_explanation_informativeness_mean']):.2f}",
            "input / output tokens per run": f"{float(c['input_tokens_mean']):,.0f} / {float(c['output_tokens_mean']):,.0f}",
            "max output tokens; runs at the 32k limit": f"{max(r['output_tokens'] for r in rs):,}; "
                                                        f"{sum('within_token_limit' in r['failed_check_names'] for r in rs)}",
            "cost, 123 runs": f"${cost[m]:.2f}" + ("*" if model_of[m] in QWEN_COST else ""),
            "cost per passed run": f"${cost[m] / npass:.4f}",
        })
    keys = list(rows[0])
    out.append("## 1. Per model\n\n" + md_table(["", *ORDER], [[k, *[r[k] for r in rows]] for k in keys])
               + "\n\n\\* Qwen cost from the run log (27b an upper bound).")
    best = max(p2.values())
    band = [m for m in ORDER if best - p2[m] <= 0.09]
    cheapest = min(band, key=lambda m: cost[m])
    out.append(f"Best pass^2 {best:.3f}; within 0.09 of it: {', '.join(band)}; cheapest of those: "
               f"{cheapest} (${cost[cheapest]:.2f}).")

    # 2. pairs
    for kind, a, b in pairs:
        rows_c = [x for x in comps if short(x["version_a"]) == a and short(x["version_b"]) == b]
        cl_a, cl_b = list(cells[a].values()), list(cells[b].values())
        npa, npb = sum(r["passed"] for r in by[a]), sum(r["passed"] for r in by[b])
        head = (f"## Pair ({kind}) {a} vs {b}\n\n"
                f"pass^2 {p2[a]:.3f} vs {p2[b]:.3f} (gap {p2[b] - p2[a]:+.3f}); task-only "
                f"{pass_hat(cl_a, 2, 'task_only'):.3f} vs {pass_hat(cl_b, 2, 'task_only'):.3f}; cost "
                f"${cost[a]:.2f} vs ${cost[b]:.2f} (b/a {cost[b] / cost[a]:.2f}); per passed run "
                f"${cost[a] / npa:.4f} vs ${cost[b] / npb:.4f}; cross-model similarity "
                f"{sims[frozenset((a, b))]:.3f}\n\n")
        t1 = md_table(["metric", "role", "nonzero", "median diff", "r", "p", "p_holm", "sig", "could reach"],
                      [[x["metric"], x["role"], x["n_nonzero"], f"{float(x['median_difference']):.3g}",
                        f"{float(x['rank_biserial']):.2f}" if x["rank_biserial"] else "",
                        f"{float(x['p_value']):.2g}", f"{float(x['p_holm']):.2g}", x["significant"],
                        x["could_reach_significance"]] for x in rows_c])
        diff = []
        for case in sorted(cells[a]):
            pa = sum(r["passed"] for r in cells[a][case])
            pb = sum(r["passed"] for r in cells[b][case])
            if pa != pb:
                fa = collections.Counter(f for r in cells[a][case] if not r["passed"] for f in set(r["families"]))
                fb = collections.Counter(f for r in cells[b][case] if not r["passed"] for f in set(r["families"]))
                diff.append([case, cells[a][case][0]["category"], f"{pa} vs {pb}",
                             ", ".join(f"{f} {n}" for f, n in fa.items()),
                             ", ".join(f"{f} {n}" for f, n in fb.items())])
        out.append(head + t1 + "\n\n" + md_table(["case", "category", "passes", f"{a} failing runs",
                                                  f"{b} failing runs"], diff))

    # 3. family signature
    rows = []
    for fam in ("Claude", "GPT", "Qwen"):
        ms = [m for m in ORDER if FAMILY[m] == fam]
        rs = [r for m in ms for r in by[m]]
        fc = collections.Counter(conflict(r) for m in ms for c in FORMAT_CASES for r in cells[m][c])
        rows.append([fam, " / ".join(f"{p2[m]:.3f}" for m in ms),
                     f"passes {fc['passes']}, envelope {fc['envelope']}, rule 2 {fc['rule 2']}",
                     f"{mean(r['expl_words'] for r in rs):.0f}", f"{mean(r['code_lines'] for r in rs):.1f}",
                     " / ".join(f"{float(cfg[m]['ast_shape_similarity']):.3f}" for m in ms),
                     " / ".join(f"{float(cfg[m]['output_tokens_mean']):,.0f}" for m in ms),
                     " / ".join(f"${cost[m]:.2f}" for m in ms)])
    out.append("## 3. Family signature (strong / small)\n\n" + md_table(
        ["family", "pass^2", "format-conflict cases (18 runs)", "explanation words", "code lines",
         "AST shape", "output tokens", "cost"], rows))

    # 4. cross-model similarity
    out.append("## 4. Cross-model similarity (all 15 pairs)\n\n" + md_table(
        ["pair", "similarity", "planned"],
        [[" vs ".join(sorted(p)), f"{s:.3f}",
          "yes" if any(frozenset((a, b)) == p for _, a, b in pairs) else ""]
         for p, s in sorted(sims.items(), key=lambda kv: -kv[1])]))
    OUT.write_text("\n\n".join(out) + "\n")
    print(OUT)


if __name__ == "__main__":
    main()
