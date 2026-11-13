"""Incident model experiment: per-model characterization and the 9 planned pairs.

Reads storage/metrics/model_incident/{runs.jsonl,configs.csv,comparisons.csv,version_pairs.csv}
and experiments/comparisons.yaml; writes storage/analysis/incident/models.md. Descriptive only:
significance is copied from comparisons.csv. Measures are defined in docs/results_incident.md
§5.0 before they were computed.

Qwen costs are not stored per run (OpenRouter); QWEN_COST holds the run-log totals of
model_incident_qwen_20261020_090639 (memory `experiment-run-status`).
"""

from __future__ import annotations

import collections
import csv
import json
from pathlib import Path

import yaml

from incident_baseline import SENS, cell_kind, family, is_tool, md_table, pass_at, pass_hat, sens_ignored

ROOT = Path(__file__).resolve().parents[2]
METRICS = ROOT / "storage/metrics/model_incident"
OUT = ROOT / "storage/analysis/incident/models.md"
ORDER = ["sonnet5", "haiku55", "gpt6_sol", "gpt6_luna", "qwen38_a95b", "qwen38_27b"]
QWEN_COST = {"qwen38_a95b": 5.59, "qwen38_27b": 2.36}
FAMS = ["tool oracle", "text: field content", "format", "length", "judge: checkeval", "judge: mcq"]


def short(version: str) -> str:
    return version.removeprefix("ii_baseline_")


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def load():
    runs = [json.loads(line) for line in (METRICS / "runs.jsonl").open()]
    for r in runs:
        r["key"] = short(r["version"])
        r["n_required"] = sum(is_tool(c) for c in r["checks"])
        r["tool_fail"] = any(is_tool(c) for c in r["failed_check_names"])
        r["n_extra"] = sum(w.startswith("extra_tool_call:") for w in r["warning_names"])
        r["ans"] = r["passed"] or all(is_tool(c) for c in r["failed_check_names"])
        r["sens_all"] = r["passed"] or all(any(sens_ignored(r, c, s) for s in SENS)
                                           for c in r["failed_check_names"])
    return runs


def main():
    runs = load()
    cfg = {short(r["version"]): r for r in csv.DictReader((METRICS / "configs.csv").open())}
    comps = list(csv.DictReader((METRICS / "comparisons.csv").open()))
    sims = {frozenset((short(r["version_a"]), short(r["version_b"]))): float(r["cross_version_similarity"])
            for r in csv.DictReader((METRICS / "version_pairs.csv").open())}
    plan = yaml.safe_load((ROOT / "experiments/comparisons.yaml").open())
    pairs = [("within", *p) for p in plan["within_family"]] + [("cross", *p) for p in plan["cross_family"]]

    by = collections.defaultdict(list)
    for r in runs:
        by[r["key"]].append(r)
    cells = {m: collections.defaultdict(list) for m in ORDER}
    for r in runs:
        cells[r["key"]][r["case_id"]].append(r)
    cost = {m: QWEN_COST.get(m) or float(cfg[m]["cost_usd_total"]) for m in ORDER}
    out = ["# Incident model experiment (baseline prompt x 6 models)\n"]

    # 1. per model
    rows = []
    for m in ORDER:
        rs, cl = by[m], list(cells[m].values())
        c = cfg[m]
        assert abs(pass_hat(cl, 2) - float(c["pass_hat_2"])) < 1e-9
        orc = [r for r in rs if r["n_required"] > 0]
        k = collections.Counter(cell_kind([r["passed"] for r in x]) for x in cl)
        fc = collections.Counter(family(n) for r in rs for n in r["failed_check_names"])
        conf = collections.Counter(r.get("enum_confidence") for r in rs if r.get("enum_confidence"))
        first = collections.Counter(r["tool_sequence"][0] for r in rs if r["tool_sequence"])
        npass = sum(r["passed"] for r in rs)
        rows.append({
            "pass@1": f"{pass_hat(cl, 1):.3f}", "pass@3": f"{pass_at(cl, 3):.3f}",
            "pass^2": f"{pass_hat(cl, 2):.3f}", "pass^3": f"{pass_hat(cl, 3):.3f}",
            "reliability gap": f"{pass_hat(cl, 1) - pass_hat(cl, 3):.3f}",
            "cells all-pass/mixed/all-fail": f"{k['pass']}/{k['mixed']}/{k['fail']}",
            "pass^2 sens.": f"{pass_hat(cl, 2, 'sens_all'):.3f}",
            "pass^2 answer only": f"{pass_hat(cl, 2, 'ans'):.3f}",
            "words mean": f"{float(c['response_words_mean']):.0f}",
            "semantic stability": f"{float(c['response_semantic_stability']):.3f}",
            "trace LCS / Jaccard": f"{float(c['tool_trace_stability_lcs']):.3f} / {float(c['tool_trace_stability_jaccard']):.3f}",
            "calls/run": f"{mean(r['n_tool_calls'] for r in rs):.1f}",
            "calls / req. path": f"{mean(r['n_tool_calls'] / r['n_required'] for r in orc):.2f}",
            "extra calls/run": f"{mean(r['n_extra'] for r in rs):.1f}",
            "tool turns; calls per turn": f"{mean(r['n_tool_turns'] for r in rs):.1f}; "
                                          f"{mean(r['mean_batch_size'] for r in rs if r.get('mean_batch_size')):.1f}",
            "runs failing tool oracle": f"{sum(r['tool_fail'] for r in orc)}/{len(orc)}",
            "first tool (top 2)": ", ".join(f"{t} {n}" for t, n in first.most_common(2)),
            "confidence high/med/low/inconcl.": "/".join(str(conf[x]) for x in ("high", "medium", "low", "inconclusive")),
            "input / output tokens per run": f"{float(c['input_tokens_mean']):,.0f} / {float(c['output_tokens_mean']):,.0f}",
            "cost, 72 runs": f"${cost[m]:.2f}" + ("*" if m in QWEN_COST else ""),
            "cost per passed run": f"${cost[m] / npass:.4f}",
            "failed gates " + " / ".join(FAMS): " / ".join(str(fc[f]) for f in FAMS),
        })
    keys = list(rows[0])
    out.append("## 1. Per model\n\n" + md_table(["", *ORDER], [[k, *[r[k] for r in rows]] for k in keys])
               + "\n\n\\* Qwen cost from the run log (memory `experiment-run-status`).")

    # 2. restraint cases per model
    rr = []
    for case in ("ii_301", "ii_302"):
        rr.append([case, *[f"{sum(r['passed'] for r in cells[m][case])}/3 ("
                           + ",".join((r.get('enum_confidence') or '-')[:4] for r in sorted(cells[m][case], key=lambda r: r['run_number'])) + ")"
                           for m in ORDER]])
    out.append("## 2. Restraint cases (passes, confidence per run)\n\n" + md_table(["case", *ORDER], rr))

    # 3. pairs
    for kind, a, b in pairs:
        rows_c = [x for x in comps if short(x["version_a"]) == a and short(x["version_b"]) == b]
        cl_a, cl_b = list(cells[a].values()), list(cells[b].values())
        head = (f"## Pair ({kind}) {a} vs {b}\n\n"
                f"pass^2 {pass_hat(cl_a, 2):.3f} vs {pass_hat(cl_b, 2):.3f}; answer only "
                f"{pass_hat(cl_a, 2, 'ans'):.3f} vs {pass_hat(cl_b, 2, 'ans'):.3f}; sens. "
                f"{pass_hat(cl_a, 2, 'sens_all'):.3f} vs {pass_hat(cl_b, 2, 'sens_all'):.3f}; "
                f"cost {cost[a]:.2f} vs {cost[b]:.2f} (ratio {max(cost[a], cost[b]) / min(cost[a], cost[b]):.1f}x); "
                f"cross-model similarity {sims[frozenset((a, b))]:.3f}\n\n")
        t1 = md_table(["metric", "nonzero", "median diff", "r", "p", "p_holm", "sig"],
                      [[x["metric"], x["n_nonzero"], x["median_difference"][:7], x["rank_biserial"][:6],
                        x["p_value"][:7], x["p_holm"][:7], x["significant"]] for x in rows_c])
        diff = []
        for case in sorted(cells[a]):
            pa = sum(r["passed"] for r in cells[a][case])
            pb = sum(r["passed"] for r in cells[b][case])
            if pa != pb:
                fa = collections.Counter(family(n) for r in cells[a][case] for n in r["failed_check_names"])
                fb = collections.Counter(family(n) for r in cells[b][case] for n in r["failed_check_names"])
                diff.append([case, cells[a][case][0]["category"], f"{pa} vs {pb}",
                             ", ".join(f"{f} {n}" for f, n in fa.items()),
                             ", ".join(f"{f} {n}" for f, n in fb.items())])
        out.append(head + t1 + "\n\n" + md_table(["case", "scenario", "passes", f"{a} failures", f"{b} failures"], diff))

    # 4. all cross-model similarities, for the ordinal reading
    out.append("## Cross-model similarity (all 15 pairs)\n\n" + md_table(
        ["pair", "similarity"], [[" vs ".join(sorted(p)), f"{s:.3f}"] for p, s in sorted(sims.items(), key=lambda kv: -kv[1])]))
    OUT.write_text("\n\n".join(out) + "\n")
    print(OUT)


if __name__ == "__main__":
    main()
