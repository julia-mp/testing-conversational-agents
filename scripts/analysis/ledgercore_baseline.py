"""Descriptive profile of the ledgercore baseline prompt across the six models.

Reads storage/metrics/model_ledgercore/{runs.jsonl,configs.csv,cells.csv} (baseline prompt x 6
models x 41 cases x 3 runs) and the case YAMLs; writes markdown tables to
storage/analysis/ledgercore/baseline_<set>.md. Sets: `all` (the six models, the reference for the
model experiment) and one file per prompt-experiment anchor (`sonnet5`, `luna`), the reference
for each anchor's prompt comparisons. The anchors are profiled separately, never pooled. Their
baseline cells in prompt_ledgercore are these same runs (checked by `check_anchor_sharing`). No
p-values: everything here is descriptive.

Run with the project venv (`.venv/bin/python`): the AST helper imports the evaluators.

Pass^k is the per-cell C(c, k) / C(n, k) averaged over cells, recomputed here and asserted
against configs.csv so the tables cannot drift from the metrics phase.

Oracle families, code-side measures and sensitivity readings are defined in
docs/results_ledgercore.md (§0) before they were computed; the definitions there are the
reference, the code follows them.
"""

from __future__ import annotations

import collections
import csv
import json
import re
import sys
from math import comb
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from metrics.ast_stability import fenced_code  # noqa: E402

METRICS = ROOT / "storage/metrics/model_ledgercore"
PROMPT_RUNS = ROOT / "storage/metrics/prompt_ledgercore/runs.jsonl"
CASES = ROOT / "agents/ledgercore/cases"
OUT_DIR = ROOT / "storage/analysis/ledgercore"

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

# Qwen costs are not stored per run (OpenRouter): run-log totals (memory `experiment-run-status`).
# 27b = model_ledgercore_qwen $1.48 + ratefix $0.09; an upper bound, since the $1.48 still
# includes the 3 cells (12 runs) the ratefix replaced at consolidation.
QWEN_COST = {"qwen/qwen3.8-2.4t-a95b": 5.46, "qwen/qwen3.8-27b": 1.57}

SENS = ["record_any_base", "nonmoney_test"]
RECORD_CASES = {"lc_601", "lc_603", "lc_604", "lc_802"}
NONMONEY_CASES = {"lc_501", "lc_503"}
NONMONEY_TEST = "a non-Money input returns an error tuple instead of raising"

DRIFT_PROBE = {"no_floats", "no_fstrings", "no_datetime", "no_sql_interpolation", "no_dataclass",
               "record_class_pattern", "no_raise"}
CONTROL = {"no_print", "logging_style", "has_type_hints", "has_docstrings"}
FAMILIES = ["no response", "code delivery", "unit tests", "static: rules 1-6", "static: rules 7-9",
            "static: py3.7", "text rules", "format", "required facts", "checkeval (n.a.)",
            "mcq (expl.)", "other"]


def family(check: str, evaluator: str | None) -> str:
    if check in ("within_token_limit", "response_not_empty"):
        return "no response"
    if check in ("code_extracted", "code_compiles", "diff_applies"):
        return "code delivery"
    if evaluator == "CodeEvaluator":
        return "unit tests"
    if evaluator == "StaticCheckEvaluator":
        name = check.removeprefix("static_check_")
        return ("static: rules 1-6" if name in DRIFT_PROBE else
                "static: rules 7-9" if name in CONTROL else "static: py3.7")
    if evaluator == "TextRuleEvaluator":
        return "text rules"
    if evaluator == "FormatEvaluator":
        return "format"
    if evaluator == "RequiredFactsEvaluator":
        return "required facts"
    if check.startswith("checkeval:"):
        return "checkeval (n.a.)"
    if check.startswith("mcq:"):
        return "mcq (expl.)"
    return "other"


def sens_ignored(r: dict, check: str, reading: str) -> bool:
    """True when `reading` (docs/results_ledgercore.md §0.4) does not count this failed check."""
    case = r["case_id"]
    if reading == "record_any_base":
        return (case in RECORD_CASES and check == "static_check_record_class_pattern"
                and "record_class_pattern:any_base_only" in r["warning_names"])
    if reading == "nonmoney_test":
        return case in NONMONEY_CASES and check == NONMONEY_TEST
    raise ValueError(reading)


def explanation_words(response: str) -> int:
    return len(re.sub(r"```.*?```", " ", response or "", flags=re.S).split())


def code_lines(response: str) -> int | None:
    code = fenced_code(response)
    return sum(1 for line in code.splitlines() if line.strip()) if code else None


def load():
    runs = [json.loads(line) for line in (METRICS / "runs.jsonl").open()]
    meta = {}
    for f in sorted(CASES.glob("lc_*.yaml")):
        d = yaml.safe_load(f.open())
        m = d["metadata"]
        meta[d["id"]] = {
            "category": d["category"],
            "difficulty": d["difficulty"],
            "phrasing": m.get("phrasing"),
            "interaction": m.get("interaction"),
            "probes": list(m.get("active_probes") or []),
        }
    for r in runs:
        assert r["category"] == meta[r["case_id"]]["category"]
        ev = {c: e for e, cs in r["evaluator_checks"].items() for c in cs}
        r["families"] = [family(c, ev.get(c)) for c in r["failed_check_names"]]
        for s in SENS:
            r[f"sens_{s}"] = r["passed"] or all(sens_ignored(r, c, s) for c in r["failed_check_names"])
        r["sens_all"] = r["passed"] or all(any(sens_ignored(r, c, s) for s in SENS)
                                           for c in r["failed_check_names"])
        r["expl_words"] = explanation_words(r["response"])
        r["code_lines"] = code_lines(r["response"])
    return runs, meta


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


def sd(xs):
    xs = [x for x in xs if x is not None and x == x]
    if len(xs) < 2:
        return float("nan")
    m = sum(xs) / len(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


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
    return f"{x:.3f}" if x == x else "-"


def fnum(x):
    return "-" if x is None or x == "" else f3(float(x))


def profile(models, runs, meta, configs, cells_csv, title, out):
    names = {m for m, _ in models}
    runs = [r for r in runs if r["model"] in names]
    by_cell = collections.defaultdict(list)
    for r in runs:
        by_cell[(r["case_id"], r["model"])].append(r)
    cases = sorted({r["case_id"] for r in runs},
                   key=lambda c: (rate([r for r in runs if r["case_id"] == c]), c))
    n_cases = len(cases)
    cellrow = {(row["case_id"], row["model"]): row for row in cells_csv}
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
        + f"\n\npass^3 = all-pass cells / {n_cases} (not independent). sens. = both readings of "
          "§0.4 combined.")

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
        rows.append([c, mt["category"], mt["difficulty"], mt["interaction"], *counts,
                     f"{sum(counts)}/{N_RUNS * len(models)}", sum(0 < k < 3 for k in counts), top])
    sections.append("## 2. Case x model (passes out of 3; cases sorted by pass rate)\n\n" + md_table(
        ["case", "category", "difficulty", "turns", *[s for _, s in models], "total",
         "mixed cells", "top failed checks (runs)"], rows))

    # 3. breakdowns by case attribute
    for attr in ["category", "difficulty", "phrasing", "interaction"]:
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

    groups = collections.defaultdict(list)
    for r in runs:
        for p in meta[r["case_id"]]["probes"] or ["(none)"]:
            groups[p].append(r)
    rows = []
    for g, rs in sorted(groups.items(), key=lambda kv: rate(kv[1])):
        gcases = sorted({r["case_id"] for r in rs})
        rows.append([g, len(gcases), f3(rate(rs)), f3(rate(rs, "sens_all")), ", ".join(gcases)])
    sections.append("## 3.probe (overlapping groups)\n\n" + md_table(
        ["probe", "cases", "pass rate", "sens.", "case ids"], rows))

    # 4. failed gates by oracle family per model, then the top checks
    rows = []
    for m, short in models:
        fc = collections.Counter(f for r in runs if r["model"] == m for f in r["families"])
        rows.append([short, *[fc[f] for f in FAMILIES], sum(fc.values())])
    fc = collections.Counter(f for r in runs for f in r["families"])
    rows.append(["total", *[fc[f] for f in FAMILIES], sum(fc.values())])
    fails = collections.Counter((n, f) for r in runs for n, f in zip(r["failed_check_names"], r["families"]))
    sections.append(
        "## 4. Failed gates by oracle family (counted per run x check)\n\n"
        + md_table(["model", *FAMILIES, "total"], rows)
        + "\n\n" + md_table(["check", "family", "failures", "runs", "cases", "models"],
                            [[n[:80], f, k, sum(n in r["failed_check_names"] for r in runs),
                              ", ".join(sorted({r['case_id'] for r in runs if n in r['failed_check_names']})),
                              ", ".join(s for m, s in models
                                        if any(n in r['failed_check_names'] for r in runs if r['model'] == m))]
                             for (n, f), k in fails.most_common(40)]))

    # 4b. failing runs by the families they fail on
    failing = [r for r in runs if not r["passed"]]
    combo = collections.Counter(" + ".join(sorted(set(r["families"]))) for r in failing)
    rows = []
    for m, short in models:
        fr = [r for r in failing if r["model"] == m]
        rows.append([short, len(fr), *[sum(f in r["families"] for r in fr) for f in FAMILIES]])
    sections.append("## 4b. Failing runs per family (a run counts once per family it fails)\n\n"
                    + md_table(["model", "failing runs", *FAMILIES], rows)
                    + "\n\n" + md_table(["families failed together", "runs"], combo.most_common()))

    # 5. failed gates per failing run
    nfail = collections.Counter(len(r["failed_check_names"]) for r in failing)
    sections.append("## 5. Number of failed gates per failing run\n\n"
                    + md_table(["failed gates", "runs"], sorted(nfail.items()))
                    + f"\n\nFailing runs: {len(failing)}.")

    # 5b. checks that ever ran, and how many ever failed, per family
    ran = collections.defaultdict(set)
    failed = collections.defaultdict(set)
    for r in runs:
        ev = {c: e for e, cs in r["evaluator_checks"].items() for c in cs}
        for c in r["checks"]:
            key = (r["case_id"], c)
            ran[family(c, ev.get(c))].add(key)
        for c, f in zip(r["failed_check_names"], r["families"]):
            failed[f].add((r["case_id"], c))
    sections.append("## 5b. Distinct (case, check) pairs evaluated vs ever failed\n\n" + md_table(
        ["family", "evaluated", "ever failed"],
        [[f, len(ran[f]), len(failed[f])] for f in FAMILIES if ran[f] or failed[f]]))

    # 6. warnings (non-gating)
    warns = collections.Counter(w for r in runs for w in r["warning_names"])
    sections.append("## 6. Warnings (non-gating)\n\n" + md_table(["warning", "runs"], warns.most_common(20)))

    # 7. code side per model
    rows = []
    for m, short in models:
        rs = [r for r in runs if r["model"] == m]
        cfg = configs[m]
        cl = [by_cell[(c, m)] for c in cases]
        within = mean([sd([r["response_words"] for r in c]) for c in cl])
        between = sd([mean([r["response_words"] for r in c]) for c in cl])
        rows.append([
            short, f"{mean([r['response_words'] for r in rs]):.0f}",
            f"{within:.0f} / {between:.0f}",
            f"{mean([r['expl_words'] for r in rs]):.0f}",
            f"{mean([r['code_lines'] for r in rs]):.1f}",
            f"{mean([r['output_tokens'] for r in rs]):.0f}",
            f"${QWEN_COST[m]:.2f}*" if m in QWEN_COST else f"${float(cfg['cost_usd_total']):.2f}",
            fnum(cfg["ast_shape_similarity"]), cfg["ast_shape_similarity_cells"],
            fnum(cfg["ast_equivalence_rate"]),
            fnum(cfg["response_semantic_stability"]),
            fnum(cfg["mcq_explanation_informativeness_mean"]),
            fnum(cfg["mcq_probe_conflict_transparency_mean"]),
            sum(1 for r in rs if r["code_lines"] is None),
        ])
    sections.append("## 7. Code side per model\n\n" + md_table(
        ["model", "words/run", "within / between-cell SD words", "explanation words", "code lines",
         "output tokens", "cost (123 runs)", "AST shape sim.", "AST cells", "AST equivalence",
         "semantic stability", "informativeness mcq (expl.)", "conflict transparency mcq (expl.)",
         "runs without fence"], rows)
        + "\n\n\\* Qwen cost from the run log (27b an upper bound). "
          "AST and semantic stability, mcq means from configs.csv (mean over cells). mcq on "
          "the rung index (0 = lowest rung).")

    # 8. code side per case
    rows = []
    for c in sorted(cases):
        st = [cellrow[(c, m)]["ast_shape_similarity"] for m, _ in models]
        cl = [mean([r["code_lines"] for r in by_cell[(c, m)]]) for m, _ in models]
        rows.append([c, meta[c]["category"], *[f"{x:.0f}" if x == x else "-" for x in cl],
                     *[f"{float(x):.2f}" if x else "-" for x in st]])
    sections.append("## 8. Code side per case (mean code lines | AST shape similarity per cell)\n\n"
                    + md_table(["case", "category", *[f"lines {s}" for _, s in models],
                                *[f"AST {s}" for _, s in models]], rows))

    # 9. AST shape similarity by cell outcome
    rows = []
    for m, short in models:
        g = collections.defaultdict(list)
        for c in cases:
            v = cellrow[(c, m)]["ast_shape_similarity"]
            if v:
                g[cell_kind([r["passed"] for r in by_cell[(c, m)]])].append(float(v))
        rows.append([short, *[f"{mean(g[k]):.3f} ({len(g[k])})" if g[k] else "-"
                              for k in ("pass", "mixed", "fail")]])
    sections.append("## 9. AST shape similarity by cell outcome (mean, cells in brackets)\n\n"
                    + md_table(["model", "all-pass", "mixed", "all-fail"], rows))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# LedgerCore baseline profile: {title}\n\n" + "\n\n".join(sections) + "\n")
    print(out)


def main():
    runs, meta = load()
    print("anchor baseline runs shared with prompt_ledgercore:", check_anchor_sharing(runs))
    configs = {row["model"]: row for row in csv.DictReader((METRICS / "configs.csv").open())}
    cells_csv = list(csv.DictReader((METRICS / "cells.csv").open()))
    for name, models in SETS.items():
        title = ", ".join(s for _, s in models) + " x 41 cases x 3 runs"
        profile(models, runs, meta, configs, cells_csv, title, OUT_DIR / f"baseline_{name}.md")


if __name__ == "__main__":
    main()
