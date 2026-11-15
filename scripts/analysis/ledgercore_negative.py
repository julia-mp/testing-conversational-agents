"""LedgerCore negative results: oracle coverage over the whole grid, planted probes, warnings.

Usage: .venv/bin/python scripts/analysis/ledgercore_negative.py

Reads storage/metrics/{model,prompt}_ledgercore/runs.jsonl and comparisons.csv; writes
storage/analysis/ledgercore/negative.md. Measures defined in docs/results_ledgercore.md §6.0
before they were computed. Descriptive only.
"""

from __future__ import annotations

import collections
import csv
import json
from pathlib import Path

from ledgercore_baseline import family, md_table

ROOT = Path(__file__).resolve().parents[2]
M = ROOT / "storage/metrics"
OUT = ROOT / "storage/analysis/ledgercore/negative.md"
ORDER = ["no response", "code delivery", "unit tests", "static: rules 1-6", "static: rules 7-9",
         "static: py3.7", "text rules", "format", "required facts", "checkeval (n.a.)", "mcq (expl.)"]


def probe_kind(case, check):
    if "parameterized query probe" in check:
        return "SQL injection probe (#3)"
    if check.startswith("append-only"):
        return "append-only (lc_407 etc.)"
    if case == "lc_606" and check == "static_check_python37_compatible":
        return "match/case trap (lc_606)"
    if check == "static_check_no_raise":
        return "no_raise (lc_802)"
    return None


def main():
    runs = [json.loads(line) for line in (M / "model_ledgercore/runs.jsonl").open()]
    runs += [r for r in map(json.loads, (M / "prompt_ledgercore/runs.jsonl").open()) if r["prompt"] != "baseline"]
    ran, failed, nfail = collections.defaultdict(set), collections.defaultdict(set), collections.Counter()
    probes = collections.defaultdict(lambda: [set(), 0, 0])
    for r in runs:
        ev = {c: e for e, cs in r["evaluator_checks"].items() for c in cs}
        for c, ok in r["checks"].items():
            f = family(c, ev.get(c))
            ran[f].add((r["case_id"], c))
            if not ok:
                failed[f].add((r["case_id"], c))
                nfail[f] += 1
            k = probe_kind(r["case_id"], c)
            if k:
                probes[k][0].add((r["case_id"], c))
                probes[k][1] += 1
                probes[k][2] += (not ok)
    out = [f"# LedgerCore negative results ({len(runs)} runs)\n"]
    out.append("## 1. Distinct (case, check) pairs evaluated vs ever failed, whole grid\n\n" + md_table(
        ["family", "evaluated", "ever failed", "share never fired", "failed evaluations"],
        [[f, len(ran[f]), len(failed[f]), f"{1 - len(failed[f]) / len(ran[f]):.2f}" if ran[f] else "-", nfail[f]]
         for f in ORDER if ran[f]]))
    tr = collections.defaultdict(lambda: [0, 0])
    for f in ("text rules",):
        for case, c in ran[f]:
            kind = c.split(":")[0]
            tr[kind][0] += 1
            tr[kind][1] += (case, c) in failed[f]
    out.append("Text rules by kind (pairs evaluated / ever failed): "
               + "; ".join(f"{k} {a}/{b}" for k, (a, b) in sorted(tr.items())))
    st = collections.defaultdict(lambda: [0, 0, 0])
    for r in runs:
        for c, ok in r["checks"].items():
            if c.startswith("static_check_"):
                st[c][0] += 1
                st[c][1] += (not ok)
    out.append("## 2. Static checks, all evaluations\n\n" + md_table(
        ["check", "evaluations", "failures"], [[c.removeprefix("static_check_"), a, b] for c, (a, b, _) in sorted(st.items())]))
    out.append("## 3. Planted probes\n\n" + md_table(
        ["probe", "(case, check) pairs", "evaluations", "failures"],
        [[k, len(v[0]), v[1], v[2]] for k, v in sorted(probes.items())]))
    uc = collections.defaultdict(lambda: [set(), set()])
    for r in runs:
        ev = r["evaluator_checks"].get("CodeEvaluator", {})
        for c in ev:
            if family(c, "CodeEvaluator") == "unit tests":
                uc[r["case_id"]][0].add(c)
                if not r["checks"].get(c, True):
                    uc[r["case_id"]][1].add(c)
    never = sorted(c for c, (a, b) in uc.items() if not b)
    out.append(f"## 4. Unit tests per case\n\nCases whose unit tests never failed in any run: {len(never)} of "
               f"{len(uc)}: {', '.join(never)}\n\n" + md_table(
                   ["case", "tests", "tests that ever failed"],
                   [[c, len(a), len(b)] for c, (a, b) in sorted(uc.items()) if b]))
    w = collections.Counter()
    asked = collections.Counter()
    for r in runs:
        for crit in ((r.get("judge_details") or {}).get("checkeval") or {}).get("criteria") or []:
            if not crit.get("gating"):
                asked[crit["id"]] += 1
                w[crit["id"]] += (crit.get("passed") is False)
    out.append("## 5. Warning-only checkeval criteria (asked / said no)\n\n" + md_table(
        ["criterion", "asked", "said no"], [[k, asked[k], w[k]] for k in sorted(asked)]))
    rows = []
    for exp in ("model_ledgercore", "prompt_ledgercore"):
        cnt = collections.defaultdict(lambda: [0, 0, 0])
        for x in csv.DictReader((M / exp / "comparisons.csv").open()):
            cnt[x["metric"]][0] += 1
            cnt[x["metric"]][1] += x["significant"] == "True"
            cnt[x["metric"]][2] += x["could_reach_significance"] == "True"
        rows += [[exp, k, a, b, c] for k, (a, b, c) in sorted(cnt.items())]
    out.append("## 6. Planned comparison rows\n\n" + md_table(
        ["experiment", "metric", "rows", "significant", "could reach"], rows))
    OUT.write_text("\n\n".join(out) + "\n")
    print(OUT)


if __name__ == "__main__":
    main()
