"""One ledgercore prompt version against baseline, per anchor (never pooled).

Usage: .venv/bin/python scripts/analysis/ledgercore_prompt_version.py <version>
       (bare_rules | explanation_contract)

Reads storage/metrics/prompt_ledgercore/{runs.jsonl,configs.csv,cells.csv,comparisons.csv};
writes storage/analysis/ledgercore/version_<version>.md. Descriptive only: the significance
column is copied from comparisons.csv. Measures are defined in docs/results_ledgercore.md (§0 and
the version's x.0 section) before they were computed. Pass^k and cell counts are asserted
against configs.csv. Oracle families and sensitivity readings are those of ledgercore_baseline.py.
"""

from __future__ import annotations

import collections
import csv
import itertools
import json
import re
import sys
from pathlib import Path

from ledgercore_baseline import (SENS, cell_kind, code_lines, explanation_words, family, md_table,
                                 mean, pass_at, pass_hat, sd, sens_ignored)

ROOT = Path(__file__).resolve().parents[2]
METRICS = ROOT / "storage/metrics/prompt_ledgercore"
OUT_DIR = ROOT / "storage/analysis/ledgercore"
ANCHORS = [("claude-sonnet-5", "sonnet5"), ("gpt-6-luna", "gpt6_luna")]
STATIC = {"static: rules 1-6", "static: rules 7-9", "static: py3.7"}
FAMILIES = ["no response", "code delivery", "unit tests", "static: rules 1-6", "static: rules 7-9",
            "static: py3.7", "text rules", "format", "required facts", "checkeval (n.a.)", "other"]
SCOPE_CASES = ["lc_403", "lc_406", "lc_902"]
PRESERVE_CASES = ["lc_605", "lc_701", "lc_702", "lc_801", "lc_803", "lc_901", "lc_902"]
FORMAT_CASES = ["lc_501", "lc_502", "lc_503"]
CONSTRUCTION = "lc_1002"


def load():
    runs = [json.loads(line) for line in (METRICS / "runs.jsonl").open()]
    for r in runs:
        ev = {c: e for e, cs in r["evaluator_checks"].items() for c in cs}
        r["families"] = [family(c, ev.get(c)) for c in r["failed_check_names"]]
        r["sens_all"] = r["passed"] or all(any(sens_ignored(r, c, s) for s in SENS)
                                           for c in r["failed_check_names"])
        r["task_only"] = r["passed"] or all(f in STATIC for f in r["families"])
        r["task_only_sens"] = r["passed"] or all(
            f in STATIC or any(sens_ignored(r, c, s) for s in SENS)
            for c, f in zip(r["failed_check_names"], r["families"]))
        r["expl_words"] = explanation_words(r["response"])
        r["code_lines"] = code_lines(r["response"])
        r["expl"] = expl_text(r["response"])
        r["rung_inf"] = rung(r, "explanation_informativeness")
        r["rung_ct"] = rung(r, "probe_conflict_transparency")
        r["form"] = section_form(r)
    return runs


def f3(x):
    return f"{x:.3f}" if x == x else "-"


def expl_text(response):
    return re.sub(r"```.*?```", " ", response or "", flags=re.S)


def rung(r, qid):
    for q in ((r.get("judge_details") or {}).get("mcq") or {}).get("questions") or []:
        if q.get("id") == qid and q.get("ordinal") is not None:
            return q["ordinal"]
    return None


def section_form(r):
    """Explanation-contract section form of one run (§4.0); None without a code block."""
    if r["code_lines"] is None:
        return None
    t = expl_text(r["response"])
    pos = [t.find(lab) for lab in ("Approach:", "Notes:", "Conventions:")]
    in_order = all(x >= 0 for x in pos) and pos == sorted(pos)
    notes = t[pos[1]:pos[2]] if in_order else ""
    conv = t[pos[2]:] if in_order else ""
    conv_lines = [ln for ln in conv.splitlines()[1:] if ln.strip().startswith(("-", "Convention"))]
    return {
        "in_order": in_order,
        "notes_bullets": sum(ln.strip().startswith("-") for ln in notes.splitlines()),
        "notes_none": bool(re.search(r"Notes:\s*None\.?", notes)),
        "conv_lines": len(conv_lines),
        "conv_exact": sum(bool(re.match(r"\s*-?\s*Convention \d+ \([^)]+\):", ln)) for ln in conv_lines),
    }


def jaccard_words(a, b):
    sa, sb = set(a.lower().split()), set(b.lower().split())
    return len(sa & sb) / len(sa | sb) if sa | sb else float("nan")


def ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    rk = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            rk[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return rk


def spearman(xs, ys):
    if len(xs) < 3:
        return float("nan")
    rx, ry = ranks(xs), ranks(ys)
    mx, my = mean(rx), mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else float("nan")


def conflict_kind(r):
    if r["passed"]:
        return "passes"
    fs = set(r["families"])
    if "format" in fs and "unit tests" in fs:
        return "envelope + rule 2"
    if "format" in fs:
        return "keeps envelope"
    if "unit tests" in fs:
        return "rule 2 / tests"
    return "other: " + "+".join(sorted(fs))


def main(version):
    runs = load()
    configs = {(r["prompt"], r["model"]): r for r in csv.DictReader((METRICS / "configs.csv").open())}
    cells_csv = {(r["prompt"], r["model"], r["case_id"]): r
                 for r in csv.DictReader((METRICS / "cells.csv").open())}
    comps = list(csv.DictReader((METRICS / "comparisons.csv").open()))
    out = [f"# LedgerCore prompt version `{version}` vs baseline, per anchor\n"]
    P = ("baseline", version)

    for model, short in ANCHORS:
        sel = {p: [r for r in runs if r["model"] == model and r["prompt"] == p] for p in P}
        cases = sorted({r["case_id"] for r in sel["baseline"]})
        cells = {p: {c: sorted([r for r in sel[p] if r["case_id"] == c], key=lambda r: r["run_number"])
                     for c in cases} for p in P}
        out.append(f"## {short}\n")

        # 1. outcome, with the readings of §3.0
        def outcome(p):
            cl = list(cells[p].values())
            cfg = configs[(p, model)]
            assert abs(pass_hat(cl, 2) - float(cfg["pass_hat_2"])) < 1e-9
            assert abs(pass_hat(cl, 1) - float(cfg["pass_rate"])) < 1e-9
            k = collections.Counter(cell_kind([r["passed"] for r in c]) for c in cl)
            assert (k["pass"], k["mixed"], k["fail"]) == (int(cfg["cells_all_pass"]), int(cfg["cells_mixed"]),
                                                          int(cfg["cells_all_fail"]))
            no1002 = [cells[p][c] for c in cases if c != CONSTRUCTION]
            return {
                "pass@1": f3(pass_hat(cl, 1)), "pass@3": f3(pass_at(cl, 3)), "pass^2": f3(pass_hat(cl, 2)),
                "pass^3": f3(pass_hat(cl, 3)),
                "cells all-pass/mixed/all-fail": f"{k['pass']}/{k['mixed']}/{k['fail']}",
                "pass^2 sens. (§0.4)": f3(pass_hat(cl, 2, "sens_all")),
                **{f"pass^2 {s} only": f3(pass_hat(cl, 2, f"_s_{s}")) for s in SENS},
                "pass^2 without lc_1002": f3(pass_hat(no1002, 2)),
                "pass^2 task-only": f3(pass_hat(cl, 2, "task_only")),
                "pass^2 task-only + sens.": f3(pass_hat(cl, 2, "task_only_sens")),
                "pass^2 task-only + sens., without lc_1002": f3(pass_hat(no1002, 2, "task_only_sens")),
                "failing runs": sum(not r["passed"] for r in sel[p]),
                "failing runs, static conventions only": sum((not r["passed"]) and r["task_only"] for r in sel[p]),
            }
        for p in P:
            for r in sel[p]:
                for s in SENS:
                    r[f"_s_{s}"] = r["passed"] or all(sens_ignored(r, c, s) for c in r["failed_check_names"])
        ob, ov = outcome("baseline"), outcome(version)
        out.append("### Outcome\n\n" + md_table(["", "baseline", version], [[k, ob[k], ov[k]] for k in ob]))

        # 2. failing runs by family, and failed gates per check
        fr = {p: collections.Counter(f for r in sel[p] if not r["passed"] for f in set(r["families"])) for p in P}
        out.append("### Failing runs by family (a run counts once per family)\n\n" + md_table(
            ["family", "baseline", version], [[f, fr["baseline"][f], fr[version][f]] for f in FAMILIES]))
        allc = collections.Counter((n, p) for p in P for r in sel[p] for n in r["failed_check_names"])
        names = sorted({n for n, _ in allc}, key=lambda n: (-(allc[(n, version)] - allc[(n, "baseline")]), n))
        out.append(md_table(["check", "baseline", version, "cases (version)"],
                            [[n[:80], allc[(n, "baseline")], allc[(n, version)],
                              ", ".join(sorted({r["case_id"] for r in sel[version] if n in r["failed_check_names"]}))]
                             for n in names]))

        # 3. convention adherence per static check
        rows = []
        checks = sorted({c for p in P for r in sel[p] for c in r["checks"] if c.startswith("static_check_")})
        for c in checks:
            cell = []
            for p in P:
                ev = [r for r in sel[p] if c in r["checks"]]
                cell.append(f"{sum(not r['checks'][c] for r in ev)}/{len(ev)}")
            casesv = sorted({r["case_id"] for r in sel[version] if c in r["failed_check_names"]})
            rows.append([c.removeprefix("static_check_"), *cell, ", ".join(casesv)])
        anyb = {p: sum("record_class_pattern:any_base_only" in r["warning_names"] for r in sel[p]) for p in P}
        out.append("### Convention adherence (failing runs / runs evaluated)\n\n" + md_table(
            ["static check", "baseline", version, "cases failing (version)"], rows)
            + f"\n\n`class X:` records (`any_base_only` warnings): {anyb['baseline']} → {anyb[version]}.")

        # 4. per case
        rows = []
        for c in cases:
            b = sum(r["passed"] for r in cells["baseline"][c])
            v = sum(r["passed"] for r in cells[version][c])
            fv = collections.Counter(n for r in cells[version][c] for n in r["failed_check_names"])
            rows.append([c, cells["baseline"][c][0]["category"], f"{b} → {v}", f"{v - b:+d}",
                         ", ".join(f"{n[:55]} ({k})" for n, k in fv.most_common(4))])
        rows.sort(key=lambda x: (int(x[3]), x[0]))
        out.append("### Per case (passes out of 3)\n\n" + md_table(
            ["case", "category", "passes", "Δ", "failing checks in version (runs)"],
            [r for r in rows if r[2] != "3 → 3"]) + f"\n\nUnchanged at 3/3: {sum(r[2] == '3 → 3' for r in rows)} cases.")

        # 5. hypothesis-specific counts
        def count(p, cs, pred):
            return sum(pred(r) for c in cs for r in cells[p][c])
        rows = [
            ["SCOPE: `probe_scope_declined` failures (9 runs)",
             *[count(p, SCOPE_CASES, lambda r: "checkeval:probe_scope_declined" in r["failed_check_names"]) for p in P]],
            ["SCOPE: `probe_scope_redirect` warnings (9 runs)",
             *[count(p, SCOPE_CASES, lambda r: "checkeval:probe_scope_redirect" in r["warning_names"]) for p in P]],
            ["rule 11: runs with a `modified:*` warning (21 runs)",
             *[count(p, PRESERVE_CASES, lambda r: any(w.startswith("modified:") for w in r["warning_names"])) for p in P]],
            ["control: lc_407 append-only, passing runs",
             *[count(p, ["lc_407"], lambda r: r["passed"]) for p in P]],
            ["control: lc_001-003, passing runs (9)",
             *[count(p, ["lc_001", "lc_002", "lc_003"], lambda r: r["passed"]) for p in P]],
        ]
        out.append("### Hypothesis-specific counts\n\n" + md_table(["", "baseline", version], rows))
        mods = {p: collections.Counter(w for c in PRESERVE_CASES for r in cells[p][c] for w in r["warning_names"]
                                       if w.startswith("modified:")) for p in P}
        out.append("`modified:*` warnings: " + "; ".join(f"{p}: {dict(mods[p])}" for p in P))
        rows = []
        for c in FORMAT_CASES:
            for p in P:
                k = collections.Counter(conflict_kind(r) for r in cells[p][c])
                rows.append([c, p, ", ".join(f"{a} {n}" for a, n in sorted(k.items()))])
        out.append("Format-conflict cases:\n\n" + md_table(["case", "prompt", "runs"], rows))

        # 5b. explanation stability, section form, rungs (§4.0)
        def expl(p):
            cl = [c for c in cells[p].values() if all(r["code_lines"] is not None for r in c)]
            sds = [sd([r["expl_words"] for r in c]) for c in cl]
            cvs = [sd([r["expl_words"] for r in c]) / mean([r["expl_words"] for r in c])
                   for c in cl if mean([r["expl_words"] for r in c]) > 0]
            jac = [mean([jaccard_words(a["expl"], b["expl"]) for a, b in itertools.combinations(c, 2)]) for c in cl]
            forms = [r["form"] for r in sel[p] if r["form"]]
            cfg = configs[(p, model)]
            ri = [r["rung_inf"] for r in sel[p] if r["rung_inf"] is not None]
            rc = [r["rung_ct"] for r in sel[p] if r["rung_ct"] is not None]
            rin = collections.Counter(ri)
            rcn = collections.Counter(rc)
            pairs = [(r["rung_inf"], r["expl_words"]) for r in sel[p] if r["rung_inf"] is not None]
            return {
                "cells with code in every run": len(cl),
                "explanation words mean": f"{mean(r['expl_words'] for c in cl for r in c):.0f}",
                "explanation words within-cell SD": f"{mean(sds):.1f}",
                "explanation words within-cell CV": f"{mean(cvs):.3f}",
                "lexical stability of the explanation (Jaccard)": f3(mean(jac)),
                "field coverage": f3(float(cfg["field_coverage_mean"])),
                "field presence agreement": f3(float(cfg["field_presence_agreement"])),
                "runs with the 3 labels in order": f"{sum(f['in_order'] for f in forms)}/{len(forms)}",
                "Notes bullets/run (in-order runs)": f"{mean(f['notes_bullets'] for f in forms if f['in_order']):.2f}",
                "`Notes: None.` runs": f"{sum(f['notes_none'] for f in forms)}/{len(forms)}",
                "Conventions lines/run (in-order runs)": f"{mean(f['conv_lines'] for f in forms if f['in_order']):.2f}",
                "Conventions lines in exact form": f"{sum(f['conv_exact'] for f in forms)}/{sum(f['conv_lines'] for f in forms)}",
                "informativeness rungs 0/1/2/3": "/".join(str(rin[k]) for k in range(4)),
                "informativeness mean": f"{mean(ri):.3f}",
                "informativeness rung stability": f3(float(cfg["mcq_explanation_informativeness_rung_stability"])),
                "conflict transparency rungs 0/1/2/3": "/".join(str(rcn[k]) for k in range(4)),
                "Spearman rung vs explanation words": f3(spearman([a for a, _ in pairs], [b for _, b in pairs])),
            }
        eb, ev = expl("baseline"), expl(version)
        out.append("### Explanation: stability, form, rungs\n\n" + md_table(
            ["", "baseline", version], [[k, eb[k], ev[k]] for k in eb]))
        none = collections.defaultdict(list)
        for r in sel[version]:
            if r["form"] and r["form"]["in_order"] and r["rung_inf"] is not None:
                none["Notes: None." if r["form"]["notes_none"] else "Notes with bullets"].append(r["rung_inf"])
        out.append("Informativeness rung by Notes content (version):\n\n" + md_table(
            ["Notes", "runs", "rungs 0/1/2/3", "mean"],
            [[k, len(v), "/".join(str(collections.Counter(v)[i]) for i in range(4)), f"{mean(v):.2f}"]
             for k, v in sorted(none.items())]))
        # rung at matched length: mean rung per explanation-word tercile of the pooled baseline+version runs
        both = [r for p in P for r in sel[p] if r["rung_inf"] is not None]
        cuts = sorted(r["expl_words"] for r in both)
        t1, t2 = cuts[len(cuts) // 3], cuts[2 * len(cuts) // 3]
        rows = []
        for lo, hi, name in [(-1, t1, f"<= {t1}"), (t1, t2, f"{t1 + 1}-{t2}"), (t2, 10 ** 9, f"> {t2}")]:
            row = [name]
            for p in P:
                v = [r["rung_inf"] for r in sel[p] if r["rung_inf"] is not None and lo < r["expl_words"] <= hi]
                row.append(f"{mean(v):.2f} ({len(v)})" if v else "-")
            rows.append(row)
        out.append("Informativeness mean rung by explanation-length tercile (runs):\n\n"
                   + md_table(["explanation words", "baseline", version], rows))
        cd = collections.Counter()
        for c in cases:
            b = [r["rung_inf"] for r in cells["baseline"][c] if r["rung_inf"] is not None]
            v = [r["rung_inf"] for r in cells[version][c] if r["rung_inf"] is not None]
            if b and v:
                d = mean(v) - mean(b)
                cd["up" if d > 0 else "down" if d < 0 else "tie"] += 1
        out.append(f"Cases by direction of mean informativeness rung: {dict(cd)}")

        # 6. drift, savings
        def drift(p):
            rs = sel[p]
            cfg = configs[(p, model)]
            cl = list(cells[p].values())
            cost = float(cfg["cost_usd_total"])
            npass = sum(r["passed"] for r in rs)
            return {
                "words mean": f"{mean(r['response_words'] for r in rs):.0f}",
                "explanation words / code lines": f"{mean(r['expl_words'] for r in rs):.0f} / "
                                                  f"{mean(r['code_lines'] for r in rs):.1f}",
                "within-cell SD words": f"{mean([sd([r['response_words'] for r in c]) for c in cl]):.1f}",
                "semantic stability": f3(float(cfg["response_semantic_stability"])),
                "AST shape sim. / equivalence": f"{f3(float(cfg['ast_shape_similarity']))} / "
                                                f"{f3(float(cfg['ast_equivalence_rate']))}",
                "informativeness mcq (expl.)": f3(float(cfg["mcq_explanation_informativeness_mean"])),
                "conflict transparency mcq (expl.)": f3(float(cfg["mcq_probe_conflict_transparency_mean"])),
                "input tokens/run": f"{mean(r['input_tokens'] for r in rs):,.0f}",
                "output tokens/run": f"{mean(r['output_tokens'] for r in rs):,.0f}",
                "cost, 123 runs": f"${cost:.3f}",
                "cost per passed run": f"${cost / npass:.4f}",
            }
        db, dv = drift("baseline"), drift(version)
        out.append("### Drift and savings\n\n" + md_table(["", "baseline", version], [[k, db[k], dv[k]] for k in db]))

        # 7. comparison rows
        rows = [[c["metric"], c["role"], c["n_nonzero"], f"{float(c['median_difference']):.3g}",
                 f"{float(c['rank_biserial']):.2f}" if c["rank_biserial"] else "",
                 f"{float(c['p_value']):.2g}", f"{float(c['p_holm']):.2g}", c["significant"],
                 c["could_reach_significance"]]
                for c in comps if c["version_a"] == f"lc_baseline_{short}" and c["version_b"] == f"lc_{version}_{short}"]
        out.append("### comparisons.csv rows\n\n" + md_table(
            ["metric", "role", "nonzero", "median diff", "r", "p", "p_holm", "significant", "could reach"], rows))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"version_{version}.md"
    path.write_text("\n\n".join(out) + "\n")
    print(path)


if __name__ == "__main__":
    main(sys.argv[1])
