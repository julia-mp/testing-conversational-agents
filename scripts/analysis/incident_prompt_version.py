"""One incident prompt version against baseline, per anchor (never pooled).

Usage: python3 scripts/analysis/incident_prompt_version.py <version>   (budget | procedure)

Reads storage/metrics/prompt_incident/{runs.jsonl,configs.csv,cells.csv,comparisons.csv};
writes storage/analysis/incident/version_<version>.md. Descriptive only: the significance
column is copied from comparisons.csv. Measures are defined in docs/results_incident.md before
they were computed. Pass^k and cell counts are asserted against configs.csv. Sensitivity
readings are those of incident_baseline.py (§0.3 of the doc).
"""

from __future__ import annotations

import collections
import csv
import json
import statistics as st
import sys
from pathlib import Path

from incident_baseline import (SENS, cell_kind, family, is_tool, md_table, pass_at, pass_hat,
                               sens_ignored)

ROOT = Path(__file__).resolve().parents[2]
METRICS = ROOT / "storage/metrics/prompt_incident"
OUT_DIR = ROOT / "storage/analysis/incident"
ANCHORS = [("claude-sonnet-5", "sonnet5"), ("gpt-6-luna", "gpt6_luna")]
TOPOLOGY = {"list_services", "get_service_dependencies"}
BUDGET = 6


def load():
    runs = [json.loads(line) for line in (METRICS / "runs.jsonl").open()]
    for r in runs:
        r["n_required"] = sum(is_tool(c) for c in r["checks"])
        r["tool_fail"] = any(is_tool(c) for c in r["failed_check_names"])
        r["n_extra"] = sum(w.startswith("extra_tool_call:") for w in r["warning_names"])
        r["sens_all"] = r["passed"] or all(any(sens_ignored(r, c, s) for s in SENS)
                                           for c in r["failed_check_names"])
    return runs


def f3(x):
    return f"{x:.3f}"


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def side(base, ver, fmt, fn):
    return f"{fmt.format(fn(base))} → {fmt.format(fn(ver))}"


def main(version):
    runs = load()
    configs = {(r["prompt"], r["model"]): r for r in csv.DictReader((METRICS / "configs.csv").open())}
    cells_csv = {(r["prompt"], r["model"], r["case_id"]): r
                 for r in csv.DictReader((METRICS / "cells.csv").open())}
    comps = list(csv.DictReader((METRICS / "comparisons.csv").open()))
    out = [f"# Incident prompt version `{version}` vs baseline, per anchor\n"]

    for model, short in ANCHORS:
        sel = {p: [r for r in runs if r["model"] == model and r["prompt"] == p] for p in ("baseline", version)}
        cases = sorted({r["case_id"] for r in sel["baseline"]})
        cells = {p: {c: sorted([r for r in sel[p] if r["case_id"] == c], key=lambda r: r["run_number"])
                     for c in cases} for p in sel}
        out.append(f"## {short}\n")

        # 1. outcome
        def outcome(p):
            cl = list(cells[p].values())
            cfg = configs[(p, model)]
            assert abs(pass_hat(cl, 2) - float(cfg["pass_hat_2"])) < 1e-9
            assert abs(pass_hat(cl, 1) - float(cfg["pass_rate"])) < 1e-9
            k = collections.Counter(cell_kind([r["passed"] for r in c]) for c in cl)
            assert (k["pass"], k["mixed"], k["fail"]) == (int(cfg["cells_all_pass"]), int(cfg["cells_mixed"]),
                                                          int(cfg["cells_all_fail"]))
            return {"pass@1": f3(pass_hat(cl, 1)), "pass@3": f3(pass_at(cl, 3)), "pass^2": f3(pass_hat(cl, 2)),
                    "pass^3": f3(pass_hat(cl, 3)), "cells all-pass/mixed/all-fail": f"{k['pass']}/{k['mixed']}/{k['fail']}",
                    "pass@1 sens.": f3(pass_hat(cl, 1, "sens_all")), "pass^2 sens.": f3(pass_hat(cl, 2, "sens_all")),
                    "failing runs": sum(not r["passed"] for r in sel[p]),
                    "failing runs, tool oracle only": sum((not r["passed"]) and all(is_tool(c) for c in r["failed_check_names"]) for r in sel[p])}
        ob, ov = outcome("baseline"), outcome(version)
        out.append("### Outcome\n\n" + md_table(["", "baseline", version], [[k, ob[k], ov[k]] for k in ob]))

        # 2. failed gates by family
        fams = ["tool oracle", "text: field content", "format", "length", "judge: checkeval", "judge: mcq"]
        fc = {p: collections.Counter(family(n) for r in sel[p] for n in r["failed_check_names"]) for p in sel}
        out.append("### Failed gates by family (run x check)\n\n" + md_table(
            ["family", "baseline", version], [[f, fc["baseline"][f], fc[version][f]] for f in fams]))
        allc = collections.Counter((n, p) for p in sel for r in sel[p] for n in r["failed_check_names"])
        names = sorted({n for n, _ in allc}, key=lambda n: -(allc[(n, version)] - allc[(n, "baseline")]))
        out.append(md_table(["check", "baseline", version, "cases (version)"],
                            [[n[:80], allc[(n, "baseline")], allc[(n, version)],
                              ", ".join(sorted({r["case_id"] for r in sel[version] if n in r["failed_check_names"]}))]
                             for n in names]))

        # 3. cases that change
        rows = []
        for c in cases:
            b = sum(r["passed"] for r in cells["baseline"][c])
            v = sum(r["passed"] for r in cells[version][c])
            fv = collections.Counter(n for r in cells[version][c] for n in r["failed_check_names"])
            cb = mean(r["n_tool_calls"] for r in cells["baseline"][c])
            cv = mean(r["n_tool_calls"] for r in cells[version][c])
            rows.append([c, sel["baseline"][0]["category"] if False else cells["baseline"][c][0]["category"],
                         cells["baseline"][c][0]["n_required"], f"{b} → {v}", f"{v - b:+d}",
                         f"{cb:.1f} → {cv:.1f}",
                         ", ".join(f"{n[:55]} ({k})" for n, k in fv.most_common(4))])
        rows.sort(key=lambda x: (int(x[4]), x[0]))
        out.append("### Per case (passes out of 3; mean calls)\n\n" + md_table(
            ["case", "scenario", "req. path", "passes", "Δ", "calls", "failing checks in version (runs)"], rows))

        # 4. tool side
        def tools(p):
            rs = sel[p]
            orc = [r for r in rs if r["n_required"] > 0]
            cfg = configs[(p, model)]
            return {
                "calls/run mean (median)": f"{mean(r['n_tool_calls'] for r in rs):.1f} ({st.median(r['n_tool_calls'] for r in rs):g})",
                "runs with ≤6 calls": f"{sum(r['n_tool_calls'] <= BUDGET for r in rs)}/{len(rs)}",
                "runs with ≤6 calls (cases with an oracle)": f"{sum(r['n_tool_calls'] <= BUDGET for r in orc)}/{len(orc)}",
                "calls / req. path": f"{mean(r['n_tool_calls'] / r['n_required'] for r in orc):.2f}",
                "extra calls/run": f"{mean(r['n_extra'] for r in rs):.1f}",
                "tool turns/run": f"{mean(r['n_tool_turns'] for r in rs):.2f}",
                "calls per turn": f"{mean(r['mean_batch_size'] for r in rs if r.get('mean_batch_size')):.2f}",
                "distinct tools/run": f"{mean(r['n_distinct_tools'] for r in rs):.2f}",
                "redundant calls/run": f"{mean(r['n_redundant_calls'] for r in rs):.2f}",
                "runs failing tool oracle": f"{sum(r['tool_fail'] for r in orc)}/{len(orc)}",
                "trace LCS": f"{float(cfg['tool_trace_stability_lcs']):.3f}",
                "trace Jaccard": f"{float(cfg['tool_trace_stability_jaccard']):.3f}",
                "within-cell SD of calls": f"{float(cfg['n_tool_calls_within_cell_sd']):.2f}",
            }
        tb, tv = tools("baseline"), tools(version)
        out.append("### Tool side\n\n" + md_table(["", "baseline", version], [[k, tb[k], tv[k]] for k in tb]))
        byname = {p: collections.Counter(t for r in sel[p] for t in r["tool_sequence"]) for p in sel}
        out.append(md_table(["tool (total calls, 72 runs)", "baseline", version, "topology"],
                            [[t, byname["baseline"][t], byname[version][t], "yes" if t in TOPOLOGY else ""]
                             for t in sorted(set(byname["baseline"]) | set(byname[version]),
                                             key=lambda t: -byname["baseline"][t])]))
        topo = {p: sum(any(t in TOPOLOGY for t in r["tool_sequence"]) for r in sel[p]) for p in sel}
        out.append(f"Runs with at least one topology call: {topo['baseline']}/72 → {topo[version]}/72.")
        req = {p: collections.Counter(n for r in sel[p] for n in r["failed_check_names"] if is_tool(n)) for p in sel}
        out.append("Tool-oracle failures per required check:\n\n" + md_table(
            ["check", "baseline", version],
            [[n, req["baseline"][n], req[version][n]] for n in sorted(set(req["baseline"]) | set(req[version]))]))

        # 5. drift and cost
        def drift(p):
            rs = sel[p]
            cfg = configs[(p, model)]
            conf = collections.Counter(r.get("enum_confidence") for r in rs if r.get("enum_confidence"))
            cvar = sum(cells_csv[(p, model, c)]["enum_confidence_distinct"] not in ("", "0", "1") for c in cases)
            return {
                "words mean (median)": f"{mean(r['response_words'] for r in rs):.0f} ({st.median(r['response_words'] for r in rs):g})",
                "semantic stability": f"{float(cfg['response_semantic_stability']):.3f}",
                "confidence high/medium/low/inconclusive": "/".join(str(conf[k]) for k in ("high", "medium", "low", "inconclusive")),
                "cells whose confidence varies": f"{cvar}/24",
                "input tokens/run": f"{mean(r['input_tokens'] for r in rs):,.0f}",
                "output tokens/run": f"{mean(r['output_tokens'] for r in rs):,.0f}",
                "cost, 72 runs": f"${float(cfg['cost_usd_total']):.3f}",
            }
        db, dv = drift("baseline"), drift(version)
        out.append("### Drift and cost\n\n" + md_table(["", "baseline", version], [[k, db[k], dv[k]] for k in db]))

        # 6. comparison rows for this version and anchor
        rows = [[c["metric"], c["role"], c["n_nonzero"], c["median_difference"][:7], c["rank_biserial"][:6],
                 c["p_value"][:6], c["p_holm"][:6], c["significant"]]
                for c in comps if c["version_a"].endswith(f"baseline_{short}") and c["version_b"] == f"ii_{version}_{short}"]
        out.append("### comparisons.csv rows\n\n" + md_table(
            ["metric", "role", "nonzero", "median diff", "r", "p", "p_holm", "significant"], rows))

        # 7. per case tool side
        rows = []
        for c in cases:
            b, v = cells_csv[("baseline", model, c)], cells_csv[(version, model, c)]
            rows.append([c, cells["baseline"][c][0]["n_required"],
                         f"{float(b['n_tool_calls_mean']):.1f} → {float(v['n_tool_calls_mean']):.1f}",
                         f"{b['n_tool_calls_min']}-{b['n_tool_calls_max']} → {v['n_tool_calls_min']}-{v['n_tool_calls_max']}",
                         *[f"{float(b[k]):.2f} → {float(v[k]):.2f}" if b[k] and v[k] else "-"
                           for k in ("tool_trace_stability_lcs", "tool_trace_stability_jaccard")]])
        out.append("### Per case, tool side\n\n" + md_table(
            ["case", "req. path", "calls mean", "calls range", "LCS", "Jaccard"], rows))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"version_{version}.md"
    path.write_text("\n\n".join(out) + "\n")
    print(path)


if __name__ == "__main__":
    main(sys.argv[1])
