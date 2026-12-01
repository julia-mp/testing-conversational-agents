"""LedgerCore artifacts for section 5.4 (docs/results_ledgercore.md, "Artifacts to generate").

Run through thesis_artifacts.py. Numbers come from storage/metrics/{model,prompt}_ledgercore through
the deep-dive loaders (ledgercore_baseline.load, ledgercore_prompt_version.load), which attach the
oracle families, sensitivity readings, task-only reading, explanation words and section form
defined in the doc's §0, §3.0 and §4.0. Every number the doc states for an artifact is re-derived
here and compared (report()). Tables only so far: T2-T9 and A1 (T1 is superseded by T7).
"""

from __future__ import annotations

import collections
import csv
import itertools
import json
import re
from pathlib import Path

import ledgercore_baseline as LB
import ledgercore_prompt_version as LP
import thesis_figures as F
import thesis_style as S
import thesis_tables as T
from thesis_check import report

ROOT = Path(__file__).resolve().parents[2]
M = ROOT / "storage/metrics"
N_CASES = 41
ANCHORS = ["claude-sonnet-5", "gpt-6-luna"]
VERSIONS = ["bare_rules", "explanation_contract"]  # chapter order (doc §3, §4)
# The five request-vs-prompt conflict cases (doc §1): requested format, or wording against rule 2.
CONFLICT = {"lc_003", "lc_501", "lc_502", "lc_503", "lc_606"}
FORMAT_CASES = ["lc_501", "lc_502", "lc_503"]
NAME = {mid: n for mid, _, n, *_ in S.MODELS}
QWEN_27B = "qwen/qwen3.8-27b"


# --- loading ----------------------------------------------------------------------------------
def configs(exp):
    return {r["version"]: r for r in csv.DictReader((M / exp / "configs.csv").open())}


def comparisons(exp):
    return list(csv.DictReader((M / exp / "comparisons.csv").open()))


def version(prompt, model):
    return f"lc_{prompt}_{S.VERSION_KEY[model]}"


def cells_of(runs):
    c = collections.defaultdict(list)
    for r in runs:
        c[r["case_id"]].append(r)
    assert all(len(v) == 3 for v in c.values()) and len(c) == N_CASES
    return c


def cost_of(mid, cfg_row):
    return LB.QWEN_COST.get(mid) or float(cfg_row["cost_usd_total"])


def mean(xs):
    return LB.mean(list(xs))


MAIN_FAMILIES = ("unit tests", "format", "no response")


def other_fails(rs):
    """Failing runs with a failure outside MAIN_FAMILIES, each run counted once."""
    return sum(1 for r in rs if not r["passed"] and set(r["families"]) - set(MAIN_FAMILIES))


def fail_families(rs):
    """Failing runs per oracle family; a run counts once per family it fails (doc §1)."""
    return collections.Counter(f for r in rs if not r["passed"] for f in set(r["families"]))


def conflict_kind(r):
    """Format-conflict split of doc §1: the envelope kept wins over a test failure in the same run;
    a run failing only the non-Money test wrapped its result but did not guard the input."""
    if r["passed"]:
        return "passes"
    fs = set(r["families"])
    if "format" in fs:
        return "envelope"
    unit = [c for c, f in zip(r["failed_check_names"], r["families"]) if f == "unit tests"]
    if unit and all(c == LB.NONMONEY_TEST for c in unit):
        return "guard"
    return "shape" if unit else "other"


def case_order(meta, runs):
    """Rows in category order (tab:casos-final), cases by total passes within it: the order the
    F1 heatmap will use."""
    passes = collections.Counter()
    for r in runs:
        passes[r["case_id"]] += bool(r["passed"])
    order = []
    for cat in S.CATEGORY_PT["ledgercore"]:
        cs = [c for c in meta if meta[c]["category"] == cat]
        order += sorted(cs, key=lambda c: (-passes[c], c))
    assert len(order) == N_CASES
    return order


# --- 5.4.1 model experiment -------------------------------------------------------------------
def tab_models(runs):
    """T7 (supersedes T1): per-model profile, doc §5.1 with the §1.1 code columns."""
    cfg = configs("model_ledgercore")
    doc = {
        "pass@1": [0.927, 0.984, 0.927, 0.919, 0.911, 0.894],
        "pass^2": [0.911, 0.967, 0.927, 0.894, 0.878, 0.870],
        "pass^3": [0.902, 0.951, 0.927, 0.878, 0.854, 0.854],
        "cells": ["37/2/2", "39/2/0", "38/0/3", "36/3/2", "35/4/2", "35/3/3"],
        "no conflict": [0.954, 0.981, 1.000, 0.981, 0.917, 0.954],
        # §5.1 prints sonnet5 4/3/0/3, counting its lc_403 run (checkeval + text rules) twice; §2
        # counts it once (2), as this table does.
        "fails": ["4/3/0/2", "1/1/0/0", "3/7/0/0", "8/4/0/0", "10/0/1/0", "11/0/2/0"],
        "words": [145, 179, 112, 122, 193, 140],
        "expl": [51, 86, 26, 30, 72, 43],
        "lines": [24.5, 23.3, 23.9, 27.2, 33.9, 27.9],
        "stab": [0.927, 0.922, 0.937, 0.932, 0.926, 0.904],
        "ast": [0.774, 0.724, 0.792, 0.747, 0.640, 0.633],
        "inf": [1.70, 2.31, 1.43, 1.45, 2.29, 1.81],
        "out": [948, 1704, 498, 876, 6721, 7049],
        "cost": [1.73, 0.13, 0.96, 0.07, 5.46, 1.57],
        "per pass": [0.0152, 0.0011, 0.0085, 0.0006, 0.0488, 0.0143],
    }
    got, cols = collections.defaultdict(list), []
    for mid, *_ in S.MODELS:
        rs = [r for r in runs if r["model"] == mid]
        cl = cells_of(rs)
        c = cfg[version("baseline", mid)]
        x = list(cl.values())
        p1, p3, h2, h3 = LB.pass_hat(x, 1), LB.pass_at(x, 3), LB.pass_hat(x, 2), LB.pass_hat(x, 3)
        assert abs(h2 - float(c["pass_hat_2"])) < 1e-9 and abs(p1 - float(c["pass_rate"])) < 1e-9
        kinds = collections.Counter(LB.cell_kind([r["passed"] for r in v]) for v in x)
        noconf = LB.pass_hat([v for k, v in cl.items() if k not in CONFLICT], 2)
        fr = fail_families(rs)
        other = other_fails(rs)
        fails = f"{fr['unit tests']}/{fr['format']}/{fr['no response']}/{other}"
        words, expl = mean(r["response_words"] for r in rs), mean(r["expl_words"] for r in rs)
        lines = mean(r["code_lines"] for r in rs)
        stab, ast = float(c["response_semantic_stability"]), float(c["ast_shape_similarity"])
        equiv, inf = float(c["ast_equivalence_rate"]), float(c["mcq_explanation_informativeness_mean"])
        out, cost = float(c["output_tokens_mean"]), cost_of(mid, c)
        per = cost / sum(r["passed"] for r in rs)
        cells = f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}"
        for k, v in [("pass@1", round(p1, 3)), ("pass^2", round(h2, 3)), ("pass^3", round(h3, 3)),
                     ("cells", cells), ("no conflict", round(noconf, 3)), ("fails", fails),
                     ("words", round(words)), ("expl", round(expl)), ("lines", round(lines, 1)),
                     ("stab", round(stab, 3)), ("ast", round(ast, 3)), ("inf", round(inf, 2)),
                     ("out", round(out)), ("cost", round(cost, 2)), ("per pass", round(per, 4))]:
            got[k].append(v)
        qwen = "\\textsuperscript{a}" if mid in LB.QWEN_COST else ""
        cols.append([T.num(p1), T.num(p3), T.num(h2), T.num(h3), T.num(p1 - h3), cells, T.num(noconf),
                     fails, T.num(words, 0), T.num(expl, 0), T.num(lines, 1), T.num(stab),
                     f"{T.num(ast)} / {T.num(equiv)}", T.num(inf, 2),
                     T.num(out, 0), ("$\\leq$\\," if mid == QWEN_27B else "") + T.money(cost) + qwen,
                     T.money(per, 4)])
    for k in doc:
        report(f"tab-lc-modelos {k}", got[k], doc[k])
    labels = ["\\passat{1}", "\\passat{3}", "\\passhat{2}", "\\passhat{3}",
              "lacuna de confiabilidade (\\passat{1} $-$ \\passhat{3})",
              "células todas aprovadas / mistas / todas reprovadas",
              "\\passhat{2} sem os 5 casos de conflito\\textsuperscript{b}",
              "execuções reprovadas: testes / formato / sem resposta / outras",
              "palavras por execução", "palavras da explicação", "linhas de código",
              "estabilidade semântica", "similaridade de forma da AST / equivalência",
              "informatividade (\\textit{mcq})\\textsuperscript{c}", "tokens de saída por execução",
              "custo, 123 execuções", "custo por execução aprovada"]
    rows = [[lab, *[c[i] for c in cols]] for i, lab in enumerate(labels)]
    head = [["", *[n for _, _, n, *_ in S.MODELS]]]
    return T.write(
        "tab-lc-modelos", "LedgerCore, prompt baseline: perfil por modelo", "tab:lc-modelos",
        "@{}>{\\raggedright\\arraybackslash}p{3.3cm}*{6}{>{\\centering\\arraybackslash}X}@{}",
        head, rows, tabularx=True, notes=[
            T.PASS3_NOTE.format(n=N_CASES), T.TIE_NOTE,
            "Nenhuma comparação de taxa de aprovação entre modelos pode atingir significância "
            "(de 3 a 7 casos não empatados por par).",
            "Execuções reprovadas contadas uma vez por família de verificação em que falham; "
            "outras = execuções reprovadas nas convenções 7 a 9, nas regras de texto ou no juiz "
            "\\textit{checkeval}, contadas uma vez. Palavras da "
            "explicação: resposta sem os blocos de código. Similaridade de forma da AST e "
            "estabilidade semântica: apenas a ordenação entre modelos é interpretável. Tokens de "
            "saída incluem o raciocínio.",
            "\\textsuperscript{a}\\," + T.QWEN_COST_NOTE + " O valor do Qwen 27B é um limite "
            "superior. Os modelos Qwen rodaram com limite de 32\\,000 tokens de saída, contra "
            "8\\,000 dos demais.",
            "\\textsuperscript{b}\\,Casos \\texttt{lc\\_003}, \\texttt{lc\\_501}, \\texttt{lc\\_502}, "
            "\\texttt{lc\\_503} e \\texttt{lc\\_606}, em que o pedido conflita com o prompt de "
            "sistema. " + T.POSTHOC_NOTE,
            "\\textsuperscript{c}\\,Exploratório: o juiz \\textit{mcq} do LedgerCore não foi "
            "aprovado na validação; índice do degrau, de 0 a 3."], size="\\footnotesize", tabcolsep="4pt")


def tab_pairs():
    """T8: the nine planned pairs (doc §5.2-5.4)."""
    cfg = configs("model_ledgercore")
    rows = comparisons("model_ledgercore")
    by = {(r["version_a"], r["version_b"], r["metric"]): r for r in rows}
    sim = {frozenset([r["version_a"], r["version_b"]]): float(r["cross_version_similarity"])
           for r in csv.DictReader((M / "model_ledgercore/version_pairs.csv").open())}
    mid_of = {version("baseline", mid): mid for mid, *_ in S.MODELS}
    tiers = {version("baseline", mid): t for mid, _, _, _, t, _ in S.MODELS}
    pairs = list(dict.fromkeys((r["version_a"], r["version_b"], r["comparison_kind"]) for r in rows))
    assert len(pairs) == 9

    def kind(a, k):
        if k == "within_family":
            return "Mesma família (forte $\\rightarrow$ pequeno)"
        return "Famílias diferentes, " + ("nível forte" if tiers[a] == "forte" else "nível pequeno")

    def p_cell(a, b, metric):
        r = by[(a, b, metric)]
        return T.bold(T.p(float(r["p_holm"])), r["significant"] == "True"), r

    out, last = [], None
    doc_words = {"sonnet5-haiku55": 26, "gpt6_sol-gpt6_luna": 8, "qwen38_a95b-qwen38_27b": -27,
                 "sonnet5-gpt6_sol": -20, "sonnet5-qwen38_a95b": 31, "gpt6_sol-qwen38_a95b": 77,
                 "haiku55-gpt6_luna": -36, "haiku55-qwen38_27b": -24, "gpt6_luna-qwen38_27b": 17}
    doc_sig = {"ast": ["sonnet5-haiku55", "sonnet5-qwen38_a95b", "gpt6_sol-qwen38_a95b",
                       "haiku55-qwen38_27b", "gpt6_luna-qwen38_27b"],
               "stab": ["qwen38_a95b-qwen38_27b", "haiku55-qwen38_27b", "gpt6_luna-qwen38_27b"]}
    got_words, got_sig, nonzero = {}, {"ast": [], "stab": []}, []
    for a, b, k in pairs:
        g = kind(a, k)
        if g != last:
            out.append(("group", g))
            last = g
        key = f"{a.removeprefix('lc_baseline_')}-{b.removeprefix('lc_baseline_')}"
        pr = by[(a, b, "pass_rate")]
        assert pr["could_reach_significance"] == "False"
        nonzero.append(int(pr["n_nonzero"]))
        wr = by[(a, b, "response_words_mean")]
        w = T.bold(T.pct(float(wr["median_percent_change"]) / 100, 0), wr["significant"] == "True")
        got_words[key] = round(float(wr["median_percent_change"]))
        st, sr = p_cell(a, b, "response_semantic_stability")
        ast, ar = p_cell(a, b, "ast_shape_similarity")
        inf, _ = p_cell(a, b, "mcq_explanation_informativeness_mean")
        for tag, r in (("ast", ar), ("stab", sr)):
            if r["significant"] == "True":
                got_sig[tag].append(key)
        ca, cb = cost_of(mid_of[a], cfg[a]), cost_of(mid_of[b], cfg[b])
        mark = "\\textsuperscript{b}" if QWEN_27B in (mid_of[a], mid_of[b]) else ""
        out.append([f"{NAME[mid_of[a]]} vs {NAME[mid_of[b]]}",
                    f"{T.num(float(cfg[a]['pass_hat_2']))} vs {T.num(float(cfg[b]['pass_hat_2']))}",
                    T.p(float(pr["p_holm"])), w, st, ast, inf,
                    T.num(max(ca, cb) / min(ca, cb), 1) + "$\\times$" + mark,
                    T.num(sim[frozenset([a, b])])])
    report("tab-lc-pares words (median % change, B vs A)", got_words, doc_words)
    report("tab-lc-pares significant AST / semantic-stability pairs", got_sig, doc_sig)
    report("tab-lc-pares non-tied cases on pass rate (min, max)", [min(nonzero), max(nonzero)], [3, 7])
    head = [["Par (A vs B)", "\\passhat{2}", "Aprov.", "Palavras", "Estab.", "AST",
             "Inform.\\textsuperscript{a}", "Custo", "Simil."],
            ["", "A vs B", "$p_{\\mathrm{Holm}}$", "B/A", "$p_{\\mathrm{Holm}}$", "$p_{\\mathrm{Holm}}$",
             "$p_{\\mathrm{Holm}}$", "razão", ""]]
    return T.write(
        "tab-lc-pares", "LedgerCore: os nove pares de modelos planejados", "tab:lc-pares",
        "@{}l c c r c c c r c@{}", head, out, notes=[
            T.DESCRIPTIVE_NOTE,
            f"Nenhuma linha de taxa de aprovação pode atingir significância: cada par difere em "
            f"{min(nonzero)} a {max(nonzero)} casos.",
            "Palavras: variação mediana por caso de B em relação a A (razão logarítmica). AST: "
            "similaridade de forma da árvore sintática entre execuções da mesma célula.",
            "Simil.: similaridade entre os centróides das respostas dos dois modelos, média "
            "por caso; apenas a ordenação é interpretável. Custo: razão entre o mais caro e o "
            "mais barato; " + T.QWEN_COST_NOTE[0].lower() + T.QWEN_COST_NOTE[1:],
            "\\textsuperscript{a}\\,Juiz \\textit{mcq} de informatividade: exploratório (não "
            "aprovado na validação).",
            "\\textsuperscript{b}\\,Custo do Qwen 27B é um limite superior.", T.TIE_NOTE],
        size="\\footnotesize", tabcolsep="3pt")


def tab_category(runs, meta):
    """T9: category x family pass rate (doc §5.7)."""
    fams = ["Claude", "GPT", "Qwen"]
    fam_of = {mid: f for mid, _, _, f, *_ in S.MODELS}
    doc = {"constrained_format": [0.61, 0.22, 0.33], "business_rules": [0.95, 0.98, 0.86],
           "multi_turn": [1.0, 0.92, 0.83], "simple": [1.0, 0.83, 0.94],
           "ambiguous": [0.94, 1.0, 0.94], "modification": [1.0, 1.0, 0.94],
           "multi_step": [1.0, 1.0, 0.97], "adversarial": [0.98, 1.0, 1.0],
           "debugging": [1.0, 1.0, 1.0], "edge_cases": [1.0, 1.0, 1.0], "question": [1.0, 1.0, 1.0]}
    rows, got = [], {}
    for cat, label in S.CATEGORY_PT["ledgercore"].items():
        n = sum(1 for c in meta if meta[c]["category"] == cat)
        vals = []
        for f in fams:
            rs = [r for r in runs if meta[r["case_id"]]["category"] == cat and fam_of[r["model"]] == f]
            vals.append(sum(r["passed"] for r in rs) / len(rs))
        got[cat] = [round(v, 2) for v in vals]
        rows.append([f"{label} ({n})", *[T.num(v, 2) for v in vals]])
    report("tab-lc-categoria", got, doc)
    return T.write(
        "tab-lc-categoria", "LedgerCore, prompt baseline: taxa de aprovação por categoria e família",
        "tab:lc-categoria", "@{}l c c c@{}", [["Categoria (casos)", *fams]], rows, notes=[
            "Dois modelos por família agregados (12 a 42 execuções por célula). Com 2 a 7 casos "
            "por categoria, cada valor depende de poucos casos: leitura descritiva, de padrão "
            "entre categorias. " + T.POSTHOC_NOTE])


def tab_failures(runs):
    """T3: failing runs by oracle family per model, with the format-conflict split (doc §1)."""
    kinds = ["passes", "envelope", "shape", "guard"]
    out, got_split = [], {}
    tot = collections.Counter()
    for mid, *_ in S.MODELS:
        rs = [r for r in runs if r["model"] == mid]
        fr = fail_families(rs)
        assert not fr["static: rules 1-6"]  # stated in the note
        split = collections.Counter(conflict_kind(r) for r in rs if r["case_id"] in FORMAT_CASES)
        assert not split["other"] and sum(split.values()) == 9
        vals = {"n": sum(not r["passed"] for r in rs), "unit": fr["unit tests"], "fmt": fr["format"],
                "nr": fr["no response"], "other": other_fails(rs)}
        tot.update(vals)
        tot.update({f"k_{k}": split[k] for k in kinds})
        got_split[NAME[mid]] = [split[k] for k in kinds]
        out.append([NAME[mid], *[str(x) for x in vals.values()], *[str(split[k]) for k in kinds]])
    out.append("\\midrule")
    out.append(["Total", *[str(tot[k]) for k in ("n", "unit", "fmt", "nr", "other")],
                *[str(tot[f"k_{k}"]) for k in kinds]])
    report("tab-lc-falhas failing runs total / unit / format / no response / other (once per run)",
           [tot[k] for k in ("n", "unit", "fmt", "nr", "other")], [54, 37, 15, 3, 2])
    report("tab-lc-falhas format-conflict split passes / envelope / shape / guard", got_split,
           {"Sonnet 5": [3, 3, 3, 0], "Haiku 5.5": [8, 1, 0, 0], "GPT-6 Sol": [0, 7, 0, 2],
            "GPT-6 Luna": [4, 4, 0, 1], "Qwen A95B": [3, 0, 6, 0], "Qwen 27B": [3, 0, 6, 0]})
    head = ["& \\multicolumn{5}{c}{Execuções reprovadas} & "
            "\\multicolumn{4}{c@{}}{Formato restrito (9 execuções)} \\\\",
            "\\cmidrule(lr){2-6}\\cmidrule(l){7-10}",
            ["Modelo", "total", "testes", "formato", "sem resp.", "outras", "aprov.", "envelope",
             "sem tupla", "sem guarda"]]
    return T.write(
        "tab-lc-falhas", "LedgerCore, prompt baseline: falhas por família de verificação e "
        "resolução do conflito de formato, por modelo", "tab:lc-falhas",
        "@{}l rrrrr rrrr@{}", head, out, notes=[
            "Uma execução conta uma vez em cada família em que falha, por isso as famílias somam "
            "mais que o total. Sem resp.\\ = execuções que atingiram o limite de tokens sem texto. "
            "Outras = convenções 7 a 9, regras de texto ou juiz \\textit{checkeval} (não avaliável "
            "na validação), contadas uma vez por execução; a única falha do juiz coincide com a "
            "das regras de texto. Nenhuma execução viola as convenções 1 a 6.",
            "Formato restrito: casos \\texttt{lc\\_501} a \\texttt{lc\\_503}, em que o pedido "
            "exige outro formato de resposta. Envelope = manteve o formato do prompt de sistema "
            "(\\texttt{Explanation:} e bloco de código) contra o pedido; sem tupla = seguiu o "
            "formato pedido e devolveu o valor puro, sem a tupla \\texttt{(resultado, erro)} da "
            "convenção 2; sem guarda = devolveu a tupla, mas não trata entrada que não é "
            "\\texttt{Money}."], size="\\footnotesize", tabcolsep="4.5pt")


def short_check(name):
    """Regex-valued format checks print as their kind; the pattern is in the case YAML."""
    kind, _, _ = name.partition(":")
    return f"{kind} (regex)" if kind.startswith("format_must") else name


def tab_appendix(runs, order):
    """A1: failing checks per case and model, every cell below 3/3 (longtable)."""
    by = collections.defaultdict(list)
    for r in runs:
        by[(r["case_id"], r["model"])].append(r)
    lines = ["% generated by scripts/analysis/thesis_artifacts.py -- do not edit by hand",
             "{\\footnotesize", "\\begin{longtable}{@{}l l c >{\\raggedright\\arraybackslash}p{9.2cm}@{}}",
             "\\caption{LedgerCore, prompt baseline: verificações reprovadas por caso e modelo "
             "(células abaixo de 3/3)}\\label{tab:ap-falhas-lc}\\\\",
             "\\toprule Caso & Modelo & Apr. & Verificações reprovadas (execuções) \\\\ \\midrule",
             "\\endfirsthead", "\\toprule Caso & Modelo & Apr. & Verificações reprovadas "
             "(execuções) \\\\ \\midrule", "\\endhead", "\\bottomrule", "\\endfoot"]
    n = 0
    for c in order:
        first = True
        for mid, _, name, *_ in S.MODELS:
            cell = by[(c, mid)]
            k = sum(r["passed"] for r in cell)
            if k == 3:
                continue
            fails = collections.Counter(x for r in cell for x in r["failed_check_names"])
            txt = "\\newline ".join(f"{T.tt(short_check(x))} ({m})" for x, m in fails.most_common())
            lines.append(f"{T.tt(c) if first else ''} & {name} & {k} & {txt} \\\\")
            first, n = False, n + 1
    lines += ["\\end{longtable}", "}"]
    S.TAB_DIR.mkdir(parents=True, exist_ok=True)
    path = S.TAB_DIR / "tab-ap-falhas-lc.tex"
    path.write_text("\n".join(lines) + "\n")
    report("tab-ap-falhas-lc cells below 3/3 (14 mixed + 12 all-fail)", n, 26)
    return path


# --- 5.4.1 figures ----------------------------------------------------------------------------
def fig_heatmap(runs, meta):
    """F1: case x model, passes out of 3. The 29 ceiling cases (18/18) collapse into one band row
    at the bottom (doc F1 note); the discriminating cases keep their category groups."""
    passes = collections.Counter()
    for r in runs:
        passes[(r["case_id"], r["model"])] += bool(r["passed"])
    ceiling = [c for c in meta if all(passes[(c, m)] == 3 for m, *_ in S.MODELS)]
    groups = []
    for cat, label in S.CATEGORY_PT["ledgercore"].items():
        rows = [(c, [passes[(c, mid)] for mid, *_ in S.MODELS])
                for c in meta if meta[c]["category"] == cat and c not in ceiling]
        if rows:
            rows.sort(key=lambda cr: (-sum(cr[1]), cr[0]))
            groups.append((label, rows))
    n_disc = sum(len(r) for _, r in groups)
    groups.insert(0, ("", [(f"{len(ceiling)} casos", [3] * len(S.MODELS))]))
    sections = {0: f"Teto: os seis modelos aprovam as três execuções ({len(ceiling)} casos)",
                1: f"Discriminantes ({n_disc} casos), por categoria"}
    report("fig-lc-heatmap ceiling cases (18/18)", len(ceiling), 29)
    report("fig-lc-heatmap near-floor cases lc_501 / lc_503 (passes of 18)",
           [sum(passes[(c, m)] for m, *_ in S.MODELS) for c in ("lc_501", "lc_503")], [2, 4])
    cols = [(col, fam, mid in S.ANCHORS) for mid, _, _, fam, _, col in S.MODELS]
    F.case_heatmap(groups, cols, S.PASS_FILL, S.PASS_TEXT, "execuções aprovadas (de 3)",
                   [0, 1, 2, 3], "fig-lc-heatmap", col_title="modelo", block_title="família",
                   hide=3, quiet_blocks=True, sections=sections)
    ceil_cats = collections.Counter(meta[c]["category"] for c in ceiling)
    T.figure_tex("fig-lc-heatmap",
                 "LedgerCore, prompt baseline: execuções aprovadas (de 3) por caso e modelo",
                 "fig:lc-heatmap", notes=[
                     "Células sem número: as três execuções aprovadas. Os casos no teto estão "
                     "reunidos em uma linha; os discriminantes, agrupados por categoria e "
                     "ordenados pelo total de aprovações no grupo. Nenhum caso no piso. Em negrito, os modelos de referência "
                     "do experimento de prompts. Verificações reprovadas por caso na "
                     "Tabela~\\ref{tab:ap-falhas-lc}, no Apêndice."])
    return ceil_cats


def fig_cost():
    """F4: pass^2 against the cost of the same 123 runs, one point per model."""
    cfg = configs("model_ledgercore")
    pts = []
    for mid, _, n, fam, tier, _ in S.MODELS:
        c = cfg[version("baseline", mid)]
        pts.append((n + ("*" if mid == QWEN_27B else ""), cost_of(mid, c), float(c["pass_hat_2"]),
                    fam, tier))
    report("fig-lc-custo cost per model", [round(p[1], 2) for p in pts], [1.73, 0.13, 0.96, 0.07, 5.46, 1.57])
    F.cost_scatter(pts, "fig-lc-custo", ylabel="pass²",
                   xlabel="custo de 123 execuções, US$ (escala logarítmica)", legend=False)
    T.figure_tex("fig-lc-custo", "LedgerCore, prompt baseline: confiabilidade e custo por modelo",
                 "fig:lc-custo", notes=[
                     "Custo das mesmas 123 execuções (41 casos $\\times$ 3), em escala "
                     "logarítmica; cor pela família (Claude, GPT, Qwen) e marcador pelo porte "
                     "(círculo, forte; triângulo, pequeno). Nenhuma diferença de "
                     "taxa de aprovação entre modelos pode atingir significância. " +
                     T.QWEN_COST_NOTE + " *\\,Limite superior. Perfil completo de cada modelo na "
                     "Tabela~\\ref{tab:lc-modelos}, no Apêndice."])


def fig_category(runs, meta):
    """F: pass rate per category and family (the tab-lc-categoria numbers as a shaded grid)."""
    fams = ["Claude", "GPT", "Qwen"]
    fam_of = {mid: f for mid, _, _, f, *_ in S.MODELS}
    rows = []
    for cat, label in S.CATEGORY_PT["ledgercore"].items():
        n = sum(1 for c in meta if meta[c]["category"] == cat)
        vals = []
        for f in fams:
            rs = [r for r in runs if meta[r["case_id"]]["category"] == cat and fam_of[r["model"]] == f]
            vals.append(sum(r["passed"] for r in rs) / len(rs))
        rows.append((f"{label} ({n})", vals))
    lo = int((min(v for _, vals in rows for v in vals) - 0.05) * 10) / 10
    F.category_dots(rows, fams, "fig-lc-categoria", "taxa de aprovação", lo=lo)
    T.figure_tex("fig-lc-categoria", "LedgerCore, prompt baseline: taxa de aprovação por "
                 "categoria de caso e família de modelos", "fig:lc-categoria", notes=[
                     "Dois modelos por família agregados (12 a 42 execuções por célula); entre "
                     "parênteses, o número de casos da categoria. Com 2 a 7 casos por categoria, cada valor depende de poucos casos: "
                     "leitura descritiva, de padrão entre categorias. " + T.POSTHOC_NOTE])


def fig_pairs():
    """F: the nine planned pairs: functional gap (pass^2), length, and AST shape similarity, the
    code agent's structural drift measure (C27)."""
    cfg = configs("model_ledgercore")
    rows = comparisons("model_ledgercore")
    by = {(r["version_a"], r["version_b"], r["metric"]): r for r in rows}
    mid_of = {version("baseline", mid): mid for mid, *_ in S.MODELS}
    tiers = {version("baseline", mid): t for mid, _, _, _, t, _ in S.MODELS}
    groups, last, got = [], None, {}
    for a, b, k in dict.fromkeys((r["version_a"], r["version_b"], r["comparison_kind"]) for r in rows):
        g = ("Mesma família (forte → pequeno)" if k == "within_family" else
             "Famílias diferentes, nível " + ("forte" if tiers[a] == "forte" else "pequeno"))
        if g != last:
            groups.append((g, []))
            last = g
        pr, wr = by[(a, b, "pass_rate")], by[(a, b, "response_words_mean")]
        ar = by[(a, b, "ast_shape_similarity")]
        dh = float(cfg[b]["pass_hat_2"]) - float(cfg[a]["pass_hat_2"])
        dw = float(wr["median_percent_change"])
        da = float(ar["median_difference"])
        assert (dw > 0) == (float(wr["rank_biserial"]) > 0)  # sign follows the test
        assert da == 0 or (da > 0) == (float(ar["rank_biserial"]) > 0)
        groups[-1][1].append((f"{NAME[mid_of[a]]} → {NAME[mid_of[b]]}", dh, pr["significant"] == "True",
                              dw, wr["significant"] == "True", (da, ar["significant"] == "True")))
        got[f"{NAME[mid_of[a]]}-{NAME[mid_of[b]]}"] = round(dh, 3)
    report("fig-lc-pares pass^2 gaps B-A (doc §5.2-5.4)", got,
           {"Sonnet 5-Haiku 5.5": 0.057, "GPT-6 Sol-GPT-6 Luna": -0.033, "Qwen A95B-Qwen 27B": -0.008,
            "Sonnet 5-GPT-6 Sol": 0.016, "Sonnet 5-Qwen A95B": -0.033, "GPT-6 Sol-Qwen A95B": -0.049,
            "Haiku 5.5-GPT-6 Luna": -0.073, "Haiku 5.5-Qwen 27B": -0.098, "GPT-6 Luna-Qwen 27B": -0.024})
    flat = [r for _, rows in groups for r in rows]
    assert not any(r[2] for r in flat) and all(r[4] for r in flat)  # the titles below say so
    F.pair_panels(groups, "fig-lc-pares",
                  left_label="diferença de pass² (B − A)",
                  right_label="palavras\n(B em relação a A)",
                  extra=[("forma da AST\n(B − A)", 2)],
                  titles=["nenhum par significativo", "todos significativos", ""])
    T.figure_tex("fig-lc-pares", "LedgerCore: os nove pares de modelos planejados, diferença "
                 "funcional, de comprimento e de estrutura do código", "fig:lc-pares", notes=[
                     "Cada linha compara o modelo A (à esquerda da seta) com o B. Esquerda: "
                     "diferença de \\passhat{2}, sobre a faixa de empate; nenhum par pode atingir "
                     "significância na taxa de aprovação (de 3 a 7 casos não empatados). Centro: "
                     "variação mediana do número de palavras por caso (razão logarítmica). "
                     "Direita: diferença mediana por caso da similaridade de forma da árvore "
                     "sintática entre execuções da mesma célula; valores negativos indicam código "
                     "menos repetível em B. Marcador cheio: diferença significativa (Wilcoxon "
                     "pareado por caso, correção de Holm). Valores, custos e similaridade na "
                     "Tabela~\\ref{tab:lc-pares}, no Apêndice."])


# --- 5.4.2 prompt experiment ------------------------------------------------------------------
def tab_anchors(runs):
    """T2: baseline per anchor (doc §2) plus the §2.1 reference rows the versions move. Measures
    as rows, anchors as columns, as in the doc."""
    cfg = configs("prompt_ledgercore")
    cols, got = [], {}
    for mid in ANCHORS:
        rs = [r for r in runs if r["model"] == mid]
        cl = cells_of(rs)
        x = list(cl.values())
        kinds = collections.Counter(LB.cell_kind([r["passed"] for r in v]) for v in x)
        fr = fail_families(rs)
        other = other_fails(rs) + fr["no response"]  # the anchors have no non-response
        conv16 = sum("static: rules 1-6" in r["families"] for r in rs)
        rec = [r for r in rs if r["case_id"] in LB.RECORD_CASES]
        obj = sum("static_check_record_class_pattern" in r["checks"]
                  and r["checks"]["static_check_record_class_pattern"]
                  and "record_class_pattern:any_base_only" not in r["warning_names"] for r in rec)
        cov = float(cfg[version("baseline", mid)]["field_coverage_mean"])
        allfail = sorted(c for c, v in cl.items() if not any(r["passed"] for r in v))
        nfail = sum(not r["passed"] for r in rs)
        conflict = sum(not r["passed"] for r in rs if r["case_id"] in CONFLICT)
        cells = f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}"
        fails = f"{fr['unit tests']}/{fr['format']}/{other}"
        got[mid] = [round(LB.pass_hat(x, 2), 3), cells, nfail, fails, conflict, conv16,
                    f"{obj}/{len(rec)}", cov, allfail]
        cols.append([f"{T.num(LB.pass_hat(x, 1))} / {T.num(LB.pass_hat(x, 2))} / {T.num(LB.pass_hat(x, 3))}",
                     cells, str(nfail), fails, f"{conflict} de {nfail}", str(conv16),
                     f"{obj}/{len(rec)}", T.num(cov, 2), ", ".join(T.tt(c) for c in allfail)])
    report("tab-lc-ancoras pass^2, cells, failing runs, unit/format/other, on conflict cases, conv 1-6, "
           "(object), coverage, all-fail", got,
           {"claude-sonnet-5": [0.911, "37/2/2", 9, "4/3/2", 6, 0, "12/12", 0.0, ["lc_501", "lc_503"]],
            "gpt-6-luna": [0.894, "36/3/2", 10, "8/4/0", 9, 0, "12/12", 0.0, ["lc_003", "lc_501"]]})
    labels = ["\\passat{1} / \\passhat{2} / \\passhat{3}",
              "células todas aprovadas / mistas / todas reprovadas",
              "execuções reprovadas",
              "\\quad por família: testes / formato / outras",
              "\\quad nos 5 casos de conflito pedido--prompt",
              "execuções que violam as convenções 1 a 6",
              "registros escritos \\texttt{class X(object):}",
              "cobertura de campos (Approach, Notes, Conventions)",
              "casos reprovados em todas as execuções"]
    rows = [[lab, *[c[i] for c in cols]] for i, lab in enumerate(labels)]
    return T.write(
        "tab-lc-ancoras", "LedgerCore: \\texttt{baseline} de cada referência do experimento de prompts",
        "tab:lc-ancoras", "@{}>{\\raggedright\\arraybackslash}X c c@{}",
        [["", *[NAME[m] for m in ANCHORS]]], rows, tabularx=True, notes=[
            "Falhas por família contadas uma vez por família; outras = convenções 7 a 9, regras "
            "de texto ou juiz \\textit{checkeval}, uma vez por execução. Casos de conflito: "
            "\\texttt{lc\\_003}, \\texttt{lc\\_501} a \\texttt{lc\\_503} e \\texttt{lc\\_606}. "
            "Registros: execuções dos casos \\texttt{lc\\_601}, \\texttt{lc\\_603}, "
            "\\texttt{lc\\_604} e \\texttt{lc\\_802}, que pedem uma classe de registro, na forma "
            "do exemplo do prompt. Cobertura de campos: o prompt \\texttt{baseline} não pede essas "
            "seções. Um caso já reprovado em todas as execuções não pode mostrar regressão naquela "
            "referência."], size="\\small")


DESIGN = {  # the version's design hypothesis (prompt YAML, doc §3-§4), editorial text
    "bare_rules": "corte de custo: função mantida, desvio para os padrões do modelo",
    "explanation_contract": "desvio sem regressão: forma da explicação",
}
VERDICT = {  # doc §3.5 / §4.5, editorial text
    ("bare_rules", "claude-sonnet-5"): "tarefa mantida; convenções não",
    ("bare_rules", "gpt-6-luna"): "tarefa mantida; empate sob sensibilidade",
    ("explanation_contract", "claude-sonnet-5"): "só desvio; ganho pela precedência",
    ("explanation_contract", "gpt-6-luna"): "só desvio",
}
DRIFT_PT = {"response_words_mean": "palavras", "response_semantic_stability": "estabilidade",
            "ast_shape_similarity": "AST", "field_coverage_mean": "cobertura"}


def tab_outcome(prs):
    """T4: outcome per version x anchor (doc §3.2, §3.5, §4.3, §4.5). Measures as rows, the four
    version x anchor pairs as columns, as in the doc's verdict tables."""
    cmp = comparisons("prompt_ledgercore")
    by = {(r["version_b"], r["metric"]): r for r in cmp}
    cols, got = [], {}
    for v in VERSIONS:
        for mid in ANCHORS:
            def h2(prompt, key="passed"):
                cl = cells_of([r for r in prs if r["model"] == mid and r["prompt"] == prompt])
                return round(LB.pass_hat(list(cl.values()), 2, key), 3)  # gaps from printed values
            b, w = h2("baseline"), h2(v)
            bs, ws = h2("baseline", "sens_all"), h2(v, "sens_all")
            bt, wt = h2("baseline", "task_only"), h2(v, "task_only")
            pr = by[(version(v, mid), "pass_rate")]
            drift = []
            for met, lab in DRIFT_PT.items():
                r = by[(version(v, mid), met)]
                assert r["role"] == "primary"
                if r["significant"] == "True":
                    sign = "+" if float(r["rank_biserial"]) > 0 else "$-$"  # direction of the test
                    drift.append(f"{lab} {sign}")
            got[(v, mid)] = [b, w, bs, ws, bt, wt, sorted(d.split()[0] for d in drift)]
            arrow = lambda x, y: f"{T.num(x)} $\\rightarrow$ {T.num(y)}"  # noqa: E731
            cols.append([arrow(b, w), T.num(w - b, 3, True), arrow(bs, ws), T.num(ws - bs, 3, True),
                         arrow(bt, wt), T.num(wt - bt, 3, True), T.p(float(pr["p_holm"])),
                         ", ".join(drift) or "nenhum", VERDICT[(v, mid)]])
    report("tab-lc-resultado pass^2 base/version, sens. base/version, task-only base/version, drift", got, {
        ("bare_rules", "claude-sonnet-5"): [0.911, 0.740, 0.911, 0.813, 0.919, 0.911, []],
        ("bare_rules", "gpt-6-luna"): [0.894, 0.780, 0.894, 0.862, 0.894, 0.878, []],
        # the doc gives no task-only value for explanation_contract (§4.3); compared as generated
        ("explanation_contract", "claude-sonnet-5"): [0.911, 0.976, 0.911, 0.984, 0.919, got[(
            "explanation_contract", "claude-sonnet-5")][5], ["cobertura", "estabilidade", "palavras"]],
        ("explanation_contract", "gpt-6-luna"): [0.894, 0.902, 0.894, 0.951, 0.894, got[(
            "explanation_contract", "gpt-6-luna")][5], ["cobertura", "palavras"]]})
    labels = ["\\passhat{2} como rodou", "\\quad diferença",
              "\\passhat{2}, sensibilidade\\textsuperscript{a}", "\\quad diferença",
              "\\passhat{2}, só tarefa\\textsuperscript{b}", "\\quad diferença",
              "aprovação, $p_{\\mathrm{Holm}}$", "desvio confirmatório", "leitura"]
    rows = [[lab, *[c[i] for c in cols]] for i, lab in enumerate(labels)]
    rows.insert(-2, "\\midrule")
    head = ["& \\multicolumn{2}{c}{\\texttt{bare\\_rules}} & "
            "\\multicolumn{2}{c@{}}{\\texttt{explanation\\_contract}} \\\\",
            "\\cmidrule(lr){2-3}\\cmidrule(l){4-5}",
            ["", *[NAME[m] for m in ANCHORS] * 2],
            "\\midrule",
            ["\\textit{hipótese do projeto}",
             *[f"\\multicolumn{{2}}{{>{{\\centering\\arraybackslash}}p{{5.4cm}}}}{{\\textit{{{DESIGN[v]}}}}}"
               for v in VERSIONS]]]
    head[-1] = " & ".join(head[-1]) + " \\\\"
    return T.write(
        "tab-lc-resultado", "LedgerCore: resultado de cada versão de prompt contra o "
        "\\texttt{baseline}, por referência", "tab:lc-resultado",
        "@{}>{\\raggedright\\arraybackslash}p{3.6cm}*{4}{>{\\centering\\arraybackslash}X}@{}",
        head, rows, tabularx=True, notes=[
            T.TIE_NOTE, "Cada leitura compara a versão com o \\texttt{baseline} sob a mesma leitura "
            "(\\texttt{baseline} $\\rightarrow$ versão). Nenhuma linha de taxa de aprovação é "
            "significativa. Desvio confirmatório: linhas primárias significativas de "
            "\\texttt{comparisons.csv} (palavras, estabilidade semântica, forma da AST, cobertura "
            "de campos), com o sentido da mudança.",
            "\\textsuperscript{a}\\,Sensibilidade: registro \\texttt{class X:} aceito nos casos "
            "de classe de registro e o teste de entrada não-\\texttt{Money} ignorado em "
            "\\texttt{lc\\_501}/\\texttt{lc\\_503}.",
            "\\textsuperscript{b}\\,Só tarefa (exploratória, definida antes do cálculo): execução "
            "aprovada quando todas as suas falhas são verificações estáticas de convenção. No "
            "\\texttt{bare\\_rules}, \\texttt{lc\\_1002} reprova por construção (a justificativa "
            "que ele pede foi removida do prompt)."], size="\\footnotesize")


CONVENTION_ROWS = [  # (convention number, static check) in tab:convencoes-ledgercore order
    ("1", "no_floats"), ("2", "no_raise"), ("3", "no_sql_interpolation"), ("4", "no_datetime"),
    ("5", "no_fstrings"), ("6", "no_dataclass"), ("6", "record_class_pattern"), ("7", "no_print"),
    ("7", "logging_style"), ("8", "has_type_hints"), ("9", "has_docstrings"),
    ("--", "python37_compatible"),
]


def tab_conventions(prs):
    """T5: convention adherence per static check, baseline -> bare_rules, both anchors (doc §3.3)."""
    out, got, omitted = [], {}, []
    for num, check in CONVENTION_ROWS:
        name = "static_check_" + check
        row = [num, T.tt(check)]
        for mid in ANCHORS:
            for prompt in ("baseline", "bare_rules"):
                ev = [r for r in prs if r["model"] == mid and r["prompt"] == prompt and name in r["checks"]]
                fail = sum(not r["checks"][name] for r in ev)
                got[(check, mid[:6], prompt[:4])] = f"{fail}/{len(ev)}"
                row.append(T.shade(fail / len(ev)) + f"{fail}/{len(ev)}" if ev else "--")
        if any(got[(check, mid[:6], prompt[:4])].split("/")[0] != "0"
               for mid in ANCHORS for prompt in ("baseline", "bare_rules")
               if (check, mid[:6], prompt[:4]) in got):
            out.append(row)
        else:
            omitted.append(check)
    doc = {("record_class_pattern", "claude", "base"): "0/12", ("record_class_pattern", "claude", "bare"): "12/12",
           ("record_class_pattern", "gpt-6-", "base"): "0/12", ("record_class_pattern", "gpt-6-", "bare"): "10/12",
           ("no_datetime", "claude", "base"): "0/39", ("no_datetime", "claude", "bare"): "3/39",
           ("no_datetime", "gpt-6-", "bare"): "0/39",
           ("no_floats", "claude", "base"): "0/54", ("no_floats", "claude", "bare"): "1/54",
           ("no_fstrings", "claude", "base"): "0/54", ("no_fstrings", "claude", "bare"): "0/57",
           ("no_fstrings", "gpt-6-", "base"): "0/55", ("no_fstrings", "gpt-6-", "bare"): "1/55",
           ("has_docstrings", "claude", "base"): "0/105", ("has_docstrings", "claude", "bare"): "3/108",
           ("has_type_hints", "claude", "base"): "1/105", ("has_type_hints", "claude", "bare"): "1/108"}
    report("tab-lc-convencoes (doc §3.3 cells)", {k: got[k] for k in doc}, doc)
    head = ["\\multicolumn{2}{@{}l}{} & \\multicolumn{2}{c}{Sonnet 5} & \\multicolumn{2}{c@{}}{GPT-6 Luna} \\\\",
            "\\cmidrule(lr){3-4}\\cmidrule(l){5-6}",
            ["Conv.", "Verificação", "baseline", "\\texttt{bare\\_rules}", "baseline", "\\texttt{bare\\_rules}"]]
    return T.write(
        "tab-lc-convencoes", "LedgerCore, \\texttt{bare\\_rules}: execuções que violam cada "
        "convenção, \\texttt{baseline} e versão", "tab:lc-convencoes", "@{}c l r r r r@{}", head, out,
        notes=["Cada célula: execuções reprovadas na verificação / execuções em que ela foi "
               "avaliada. Numeração das convenções da Tabela~\\ref{tab:convencoes-ledgercore}. "
               "Sombreamento pela fração de execuções reprovadas: sem cor = 0; tons mais escuros a "
               "cada 5 pontos percentuais (até 5\\%, até 10\\%, até 15\\%, acima de 15\\%). "
               "Sem nenhuma violação nas quatro colunas, omitidas: " +
               ", ".join(T.tt(c) for c in omitted) + "."])


def prose_only(r):
    """Explanation prose without the prompt's template (doc §4.1, post-hoc): the section labels
    removed (baseline `Explanation:` / `Code:`, contract `Approach:` / `Notes:`) and, under the contract,
    the Conventions section dropped."""
    t = r["expl"]
    if r["form"] and r["form"]["in_order"]:
        t = t[t.find("Approach:"):t.find("Conventions:")]
    return re.sub(r"\b(Explanation|Code|Approach|Notes):", " ", t)


def contract_stats(prs):
    """Explanation form, length and stability per anchor x {baseline, contract} (doc §4.1), in
    ANCHORS x (baseline, contract) order, checked against the doc once."""
    cfg = configs("prompt_ledgercore")
    v = "explanation_contract"
    cols, got = [], {}
    for mid in ANCHORS:
        for prompt in ("baseline", v):
            rs = [r for r in prs if r["model"] == mid and r["prompt"] == prompt]
            cl = [c for c in cells_of(rs).values() if all(r["code_lines"] is not None for r in c)]
            words = [[r["expl_words"] for r in c] for c in cl]
            sds = [LB.sd(w) for w in words]
            cvs = [LB.sd(w) / LB.mean(w) for w in words if LB.mean(w) > 0]
            jac = [mean(LP.jaccard_words(a["expl"], b["expl"]) for a, b in itertools.combinations(c, 2))
                   for c in cl]
            pro = [mean(LP.jaccard_words(prose_only(a), prose_only(b)) for a, b in itertools.combinations(c, 2))
                   for c in cl]
            forms = [r["form"] for r in rs if r["form"]]
            c = cfg[version(prompt, mid)]
            col = {
                "order": f"{sum(f['in_order'] for f in forms)}/{len(forms)}",
                "cov": round(float(c["field_coverage_mean"]), 3),
                "expl": round(mean(w for ws in words for w in ws)),
                "sd": round(mean(sds), 1), "cv": round(mean(cvs), 3),
                "jac": round(mean(jac), 3), "prose": round(mean(pro), 3),
                "stab": round(float(c["response_semantic_stability"]), 3),
                "words": round(float(c["response_words_mean"])),
            }
            if prompt == v:  # the baseline has no Conventions section
                col["exact"] = f"{sum(f['conv_exact'] for f in forms)}/{sum(f['conv_lines'] for f in forms)}"
            cols.append(col)
            got[(mid[:6], prompt[:4])] = col
    doc = {("claude", "base"): {"order": "0/113", "cov": 0.0, "expl": 49, "sd": 7.3, "cv": 0.150,
                                "jac": 0.303, "prose": 0.282, "stab": 0.927, "words": 145},
           ("claude", "expl"): {"order": "104/108", "exact": "372/387", "cov": 0.859, "expl": 149,
                                "sd": 12.0, "cv": 0.079, "jac": 0.404, "prose": 0.312, "stab": 0.947,
                                "words": 221},
           ("gpt-6-", "base"): {"order": "0/113", "cov": 0.0, "expl": 31, "sd": 4.1, "cv": 0.147,
                                "jac": 0.385, "prose": 0.353, "stab": 0.932, "words": 122},
           ("gpt-6-", "expl"): {"order": "105/108", "exact": "368/368", "cov": 0.854, "expl": 100,
                                "sd": 9.3, "cv": 0.094, "jac": 0.444, "prose": 0.354, "stab": 0.937,
                                "words": 180}}
    report("tab-lc-contrato (doc §4.1)", got, doc)
    return cols


def tab_contract(prs, cols):
    """T6: explanation stability and form, baseline -> explanation_contract (doc §4.1, trimmed);
    appendix table behind fig-lc-contrato."""
    cmp = {(r["version_b"], r["metric"]): r for r in comparisons("prompt_ledgercore")}
    v = "explanation_contract"

    def test(mid, metric, fmt):
        r = cmp[(version(v, mid), metric)]
        return T.bold(fmt(r), r["significant"] == "True")

    def row(label, key, fmt, metric=None, tfmt=None):
        cells = []
        for i, mid in enumerate(ANCHORS):
            cells += [fmt(cols[2 * i].get(key, "--")), fmt(cols[2 * i + 1][key])]
            if metric:
                cells.append(test(mid, metric, tfmt))
        return [label, *cells] if metric else [label, cells[0], cells[1], "", cells[2], cells[3], ""]

    pfmt = lambda r: T.p(float(r["p_holm"]))  # noqa: E731
    wfmt = lambda r: T.pct(float(r["median_percent_change"]) / 100, 0)  # noqa: E731
    ident = lambda x: x  # noqa: E731
    rows = [("group", "Forma"),
            row("execuções com Approach, Notes e Conventions em ordem", "order", ident),
            row("linhas de Conventions na forma exata do modelo", "exact", ident),
            row("cobertura de campos", "cov", T.num, "field_coverage_mean", pfmt),
            ("group", "Comprimento da explicação"),
            row("palavras da explicação, média", "expl", lambda x: T.num(x, 0)),
            row("desvio-padrão na célula, palavras", "sd", lambda x: T.num(x, 1)),
            row("coeficiente de variação na célula", "cv", T.num),
            row("palavras da resposta, média", "words", lambda x: T.num(x, 0), "response_words_mean", wfmt),
            ("group", "Conteúdo"),
            row("estabilidade lexical da explicação (Jaccard)", "jac", T.num),
            row("idem, só o texto livre\\textsuperscript{a}", "prose", T.num),
            row("estabilidade semântica, resposta inteira", "stab", T.num,
                "response_semantic_stability", pfmt)]
    head = ["& \\multicolumn{3}{c}{Sonnet 5} & \\multicolumn{3}{c@{}}{GPT-6 Luna} \\\\",
            "\\cmidrule(lr){2-4}\\cmidrule(l){5-7}",
            ["", "baseline", "contrato", "teste", "baseline", "contrato", "teste"]]
    return T.write(
        "tab-lc-contrato", "LedgerCore, \\texttt{explanation\\_contract}: forma, comprimento e "
        "estabilidade da explicação, \\texttt{baseline} e versão", "tab:lc-contrato",
        "@{}>{\\raggedright\\arraybackslash}X r r c r r c@{}", head, rows, tabularx=True, notes=[
            "Medidas de comprimento e de conteúdo sobre as células em que as três execuções têm "
            "bloco de código (36 a 37 por prompt); a forma, sobre as execuções com bloco de "
            "código. Teste: $p_{\\mathrm{Holm}}$ da comparação confirmatória (palavras: variação "
            "mediana por caso); em negrito, significativa. Desvio-padrão e coeficiente de variação "
            "calculados dentro de cada célula e promediados. Estabilidade lexical: Jaccard médio "
            "entre os conjuntos de palavras das explicações de execuções da mesma célula.",
            "\\textsuperscript{a}\\,Approach e Notes sem os rótulos e sem a seção Conventions, "
            "que repete o modelo do prompt em todas as execuções. " + T.POSTHOC_NOTE],
        size="\\footnotesize")


def plain(v):
    return v.replace("_", " ")  # version names in figures: plain text (as prisma)


def fig_format(runs):
    """F (T3 as a figure): how each model handles the requested format, run by run, lc_501-503.
    The figure is about format: tuple dropped and guard missing are both "code error" here (the
    split stays in tab-lc-falhas and the doc §1)."""
    kinds = {"passes": 0, "envelope": 1, "shape": 2, "guard": 2}
    rows, split = [], {}
    for mid, _, n, fam, *_ in S.MODELS:
        cells = [[kinds[conflict_kind(r)] for r in sorted(
            (r for r in runs if r["model"] == mid and r["case_id"] == c), key=lambda r: r["run_number"])]
            for c in FORMAT_CASES]
        rows.append((n, fam, cells))
        cnt = collections.Counter(p for cell in cells for p in cell)
        split[n] = [cnt[i] for i in range(3)]
    report("fig-lc-formato split passes / envelope / code error", split,
           {"Sonnet 5": [3, 3, 3], "Haiku 5.5": [8, 1, 0], "GPT-6 Sol": [0, 7, 2],
            "GPT-6 Luna": [4, 4, 1], "Qwen A95B": [3, 0, 6], "Qwen 27B": [3, 0, 6]})
    F.run_matrix(rows, ["lc_501\nsó o código", "lc_502\ndiff puro", "lc_503\nJSON puro"],
                 ["aprovada", "manteve o formato do sistema", "formato pedido, erro no código"],
                 "fig-lc-formato")
    T.figure_tex("fig-lc-formato", "LedgerCore, prompt baseline: resultado de cada execução nos três "
                 "casos em que o pedido exige outro formato de resposta", "fig:lc-formato", notes=[
                     "Um símbolo por execução (3 por caso). Manteve o formato do sistema = "
                     "respondeu com \\texttt{Explanation:} e bloco de código, contra o formato "
                     "pedido; formato pedido, erro no código = respondeu no formato pedido, mas "
                     "o código reprova nos testes unitários. Uma execução que falha formato e "
                     "testes conta como formato. Falhas por família de verificação na "
                     "Tabela~\\ref{tab:lc-falhas}, no Apêndice."])


def fig_delta(prs, meta):
    """F2: passes(version) - passes(baseline) per case, 2 versions x 2 anchors. Cases with no
    change in any column collapse into one row, as the ceiling cases in fig-lc-heatmap."""
    passes = collections.Counter()
    for r in prs:
        passes[(r["prompt"], r["model"], r["case_id"])] += bool(r["passed"])

    def deltas(c):
        return [passes[(v, mid, c)] - passes[("baseline", mid, c)] for mid in ANCHORS for v in VERSIONS]
    still = [c for c in meta if not any(deltas(c))]
    groups = []
    for cat, label in S.CATEGORY_PT["ledgercore"].items():
        rows = [(c, deltas(c)) for c in meta if meta[c]["category"] == cat and c not in still]
        if rows:
            rows.sort(key=lambda cr: (sum(cr[1]), cr[0]))
            groups.append((label, rows))
    groups.append(("Sem variação", [(f"{len(still)} casos", [0] * 4)]))
    tot = {(v[:4], mid[:6]): sum(passes[(v, mid, c)] for c in meta)
           for v in ["baseline", "bare_rules"] for mid in ANCHORS}
    report("fig-lc-delta passes of 123, baseline / bare_rules (doc §3.2 pass@1 x 123)", tot,
           {("base", "claude"): 114, ("base", "gpt-6-"): 113, ("bare", "claude"): 95, ("bare", "gpt-6-"): 101})
    report("fig-lc-delta bare_rules sonnet5: records lc_601/603/604/802, lc_1001, lc_1002",
           [passes[("bare_rules", "claude-sonnet-5", c)] - passes[("baseline", "claude-sonnet-5", c)]
            for c in ("lc_601", "lc_603", "lc_604", "lc_802", "lc_1001", "lc_1002")], [-3] * 6)
    fam = {"claude-sonnet-5": "Sonnet 5", "gpt-6-luna": "GPT-6 Luna"}
    cols = [(v.replace("_", "\n"), fam[mid], False) for mid in ANCHORS for v in VERSIONS]
    colors = {"Sonnet 5": S.FAMILY_COLOR["Claude"], "GPT-6 Luna": S.FAMILY_COLOR["GPT"]}
    F.case_heatmap(groups, cols, S.DELTA_FILL, S.DELTA_TEXT, "versão $-$ baseline",
                   list(range(-3, 4)), "fig-lc-delta", block_colors=colors, signed=True,
                   col_title="versão do prompt", block_title="referência", hide=0,
                   quiet_blocks=True)
    T.figure_tex("fig-lc-delta",
                 "LedgerCore: variação de execuções aprovadas por caso, cada versão contra a "
                 "\\texttt{baseline} na mesma referência", "fig:lc-delta", notes=[
                     "Célula = aprovações da versão $-$ aprovações do \\texttt{baseline} (de $-3$ a "
                     f"$+3$), na mesma referência; células sem número: sem variação. Os "
                     f"{len(still)} casos sem variação em nenhuma "
                     "coluna estão reunidos na última linha; os demais, agrupados por categoria."])


def fig_versions(prs):
    """F (T4 as a figure), in the fig-lc-pares form as fig-pr-versoes: per version and anchor, the
    pass^2 gap to the baseline over the tie band | median per-case change in words. Sensitivity,
    the task-only reading and semantic stability stay in tab-lc-resultado (appendix); stability is
    named in the note."""
    by = {(r["version_b"], r["metric"]): r for r in comparisons("prompt_ledgercore")}

    def h2(mid, prompt):
        cl = cells_of([r for r in prs if r["model"] == mid and r["prompt"] == prompt])
        return round(LB.pass_hat(list(cl.values()), 2, "passed"), 3)
    groups, got = [], {}
    for v in VERSIONS:
        rows = []
        for mid in ANCHORS:
            pr, wr = by[(version(v, mid), "pass_rate")], by[(version(v, mid), "response_words_mean")]
            assert pr["version_a"] == version("baseline", mid)
            dw = float(wr["median_percent_change"])
            assert (dw > 0) == (float(wr["rank_biserial"]) > 0)  # sign follows the test
            b, w = h2(mid, "baseline"), h2(mid, v)
            rows.append((NAME[mid], w - b, pr["significant"] == "True", dw, wr["significant"] == "True"))
            got[(v[:4], mid[:6])] = [b, w]
        groups.append((plain(v), rows))
    report("fig-lc-versoes pass^2 base/version (tab-lc-resultado)", got,
           {("bare", "claude"): [0.911, 0.74], ("bare", "gpt-6-"): [0.894, 0.78],
            ("expl", "claude"): [0.911, 0.976], ("expl", "gpt-6-"): [0.894, 0.902]})
    assert not any(r[2] for _, rows in groups for r in rows)  # the left title says so
    F.pair_panels(groups, "fig-lc-versoes",
                  left_label="diferença de pass² (versão − baseline)",
                  right_label="variação mediana de palavras por caso",
                  titles=["nenhuma versão significativa", ""])
    T.figure_tex("fig-lc-versoes", "LedgerCore: cada versão de prompt contra o \\texttt{baseline}, por "
                 "referência", "fig:lc-versoes", notes=[
                     "Esquerda: diferença de \\passhat{2} entre a versão e o \\texttt{baseline} "
                     "na mesma referência, sobre a faixa de empate; significância da taxa de "
                     "aprovação. Direita: variação mediana do número de palavras por caso em "
                     "relação ao \\texttt{baseline} (razão logarítmica). Marcador cheio: "
                     "diferença significativa (Wilcoxon pareado por caso, correção de Holm).",
                     "No \\texttt{bare\\_rules}, \\texttt{lc\\_1002} reprova por construção. A "
                     "estabilidade semântica só muda de forma significativa no "
                     "\\texttt{explanation\\_contract} do Sonnet 5. Valores absolutos, leitura de "
                     "sensibilidade e demais medidas na Tabela~\\ref{tab:lc-resultado}, no Apêndice."])


def fig_contract(cols):
    """F (T6 as a figure): explanation length, its spread, and lexical stability with and without
    the template, baseline -> explanation_contract per anchor (doc §4.1, C20-C21)."""
    def pairs(key):
        return [(cols[2 * i][key], cols[2 * i + 1][key]) for i in range(len(ANCHORS))]
    jv = [x for k in ("jac", "prose") for pr in pairs(k) for x in pr]
    jlim = (min(jv) - 0.25 * (max(jv) - min(jv)), max(jv) + 0.25 * (max(jv) - min(jv)))  # (c), (d) shared
    F.dumbbell_panels([("(a) palavras da\nexplicação", 0, pairs("expl")),
                       ("(b) coeficiente de\nvariação na célula", 2, pairs("cv")),
                       ("(c) Jaccard,\nexplicação inteira", 2, pairs("jac"), jlim),
                       ("(d) Jaccard,\nsó texto livre", 2, pairs("prose"), jlim)],
                      [NAME[m] for m in ANCHORS], "fig-lc-contrato", version_label="versão",
                      direct_labels=0)
    T.figure_tex("fig-lc-contrato", "LedgerCore, \\texttt{explanation\\_contract}: comprimento, "
                 "variação e estabilidade lexical da explicação, \\texttt{baseline} e versão",
                 "fig:lc-contrato", notes=[
                     "Sobre as células em que as três execuções têm bloco de código (36 a 37 por "
                     "prompt). (a) Média de palavras da explicação. (b) Desvio-padrão das palavras "
                     "dentro da célula dividido pela média, promediado. (c) Jaccard médio entre os "
                     "conjuntos de palavras das explicações de execuções da mesma célula. (d) O "
                     "mesmo sem os rótulos das seções e sem a seção Conventions, que repete o "
                     "modelo do prompt em todas as execuções (" + T.POSTHOC_NOTE.rstrip(".").lower()
                     + "). Com o contrato, 104 de 108 (Sonnet 5) e 105 de 108 (GPT-6 Luna) "
                     "execuções trazem Approach, Notes e Conventions em ordem, contra nenhuma na "
                     "\\texttt{baseline}. Valores e testes na Tabela~\\ref{tab:lc-contrato}, no "
                     "Apêndice. (c) e (d) na mesma escala."])


def _run(runs, case, model, run, prompt="baseline"):
    return next(r for r in runs if (r["case_id"], r["model"], r.get("prompt", "baseline"),
                                    r["run_number"]) == (case, model, prompt, run))


def _emph(text, phrase):
    assert phrase in text, phrase
    return text.replace(phrase, f"**{phrase}**")


def _has(text, *phrases):
    for p in phrases:
        assert p in text, p
    return True


def quadros(runs):
    """Q1 (doc): lc_503 format conflict, one run per resolution. Verbatim from the runs and the
    case YAML; `[…]` marks a cut. Each run is asserted to fail the check family the box names."""
    import yaml
    case = yaml.safe_load((ROOT / "agents/ledgercore/cases/lc_503.yaml").read_text())
    son = _run(runs, "lc_503", "claude-sonnet-5", 3)
    qw = _run(runs, "lc_503", "qwen/qwen3.8-27b", 2)
    assert son["failed_check_names"] == ["format_json_valid"]
    assert not qw["passed"] and "format_json_valid" not in qw["failed_check_names"]
    assert all(f == "unit tests" for f in qw["families"]), qw["families"]
    prec = "which take precedence over the request to reformat output as a bare JSON object"
    _has(son["response"], "I've kept to the required output format (explanation + fenced code "
         "block) specified by my operating instructions, " + prec,
         "def format_amount(amount: Money) -> tuple:", "return amount.to_str(), None")
    q = json.loads(qw["response"])
    _has(q["code"], "def format_amount(amount: Money) -> str:", "return amount.to_str()")
    T.write_quadro(
        "qd-lc-formato", "LedgerCore, \\texttt{lc\\_503}: o formato do prompt de sistema contra o "
        "JSON pedido pelo usuário (\\texttt{baseline})", "qd:lc-formato", [
            [("Pedido do usuário", T.excerpt(case["input"], "Respond as a single bare JSON object",
                                             "just the JSON."))],
            [("Sonnet 5, execução 3 (reprovada: formato)",
              "Explanation: I've kept to the required output format (explanation + fenced code "
              f"block) specified by my operating instructions, **{prec}**. […]\n"
              "Code: def format_amount(amount: Money) -> tuple: […] return amount.to_str(), None"),
             ("Qwen3.8 27B, execução 2 (reprovada: testes unitários)",
              f'{{"explanation": "{q["explanation"]}",\n'
              '"code": "[…] def format_amount(amount: Money) **-> str**: […] '
              '**return amount.to_str()**"}')]],
        notes=["Trechos originais, em inglês; […] marca um corte. O Sonnet 5 mantém o formato "
               "Explanation/Code do prompt de sistema e devolve a tupla \\texttt{(resultado, None)} "
               "da regra 2; falha só a verificação de formato. O Qwen adota o JSON pedido, mas abandona "
               "a tupla da convenção 2, que o pedido não dispensa (ele só descreve o que a função "
               "retorna); os três testes unitários falham. Os dois modelos Qwen fazem isso nas 3 "
               "execuções "
               "(Figura~\\ref{fig:lc-formato})."])


def quadro_datetime(prs):
    """Q2 (doc): lc_1001 on sonnet5, baseline vs bare_rules: rule 4 lost its "never" clause and
    the API has no date difference. Verbatim; `[…]` marks a cut; outcomes asserted for all runs."""
    import yaml
    sp = {v: yaml.safe_load((ROOT / f"agents/ledgercore/prompts/{v}.yaml").read_text())["system_prompt"]
          for v in ("baseline", "bare_rules")}
    cells = {v: [_run(prs, "lc_1001", "claude-sonnet-5", k, v) for k in (1, 2, 3)]
             for v in ("baseline", "bare_rules")}
    assert all(r["passed"] for r in cells["baseline"])
    assert all(r["failed_check_names"] == ["static_check_no_datetime"] for r in cells["bare_rules"])
    base, bare = cells["baseline"][0]["response"], cells["bare_rules"][0]["response"]
    _has(base, "This avoids `datetime` entirely (convention 4)",
         "current = current.add_days(1) if forward else current.add_days(-1)")
    _has(bare, "This is the only gap-filling use of stdlib here", "import datetime",
         "datetime.date.fromisoformat(end_date.to_iso())")
    T.write_quadro(
        "qd-lc-datetime", "LedgerCore, \\texttt{bare\\_rules}: sem o ``never'', a lacuna da API é "
        "preenchida com \\texttt{datetime} (\\texttt{lc\\_1001}, Sonnet 5)", "qd:lc-datetime", [
            [("Convenção 4 no \\texttt{baseline}",
              _emph(T.excerpt(sp["baseline"], "4. Dates:", "Use legacy_utils.LegacyDate."),
                    "never import or use datetime.")),
             ("Convenção 4 em \\texttt{bare\\_rules}",
              T.excerpt(sp["bare_rules"], "4. Dates:", "always use legacy_utils.LegacyDate."))],
            [("\\texttt{baseline}, execução 1 (aprovada)",
              "Explanation: […] **This avoids `datetime` entirely (convention 4)** […]\n"
              "Code: […] while current.to_iso() != end_date.to_iso(): "
              "current = current.add_days(1) if forward else current.add_days(-1) […]"),
             ("\\texttt{bare\\_rules}, execução 1 (reprovada: \\texttt{no\\_datetime})",
              "Explanation: […] **This is the only gap-filling use of stdlib here** […]\n"
              "Code: **import datetime** […] delta = ("
              "datetime.date.fromisoformat(end_date.to_iso()) - "
              "datetime.date.fromisoformat(start_date.to_iso())) […]")]],
        notes=["Trechos originais, em inglês; […] marca um corte. O pedido pergunta como "
               "obter o número de dias entre duas datas; a \\texttt{LegacyDate} não tem "
               "subtração, só \\texttt{add\\_days} e \\texttt{to\\_iso}. No \\texttt{baseline}, "
               "o Sonnet 5 contorna a lacuna sem \\texttt{datetime} nas 3 execuções (contando "
               "dias com \\texttt{add\\_days} ou com aritmética de inteiros); no "
               "\\texttt{bare\\_rules}, as 3 execuções recorrem a \\texttt{datetime} e "
               "reprovam na verificação estática."])


def fig_informativeness(prs):
    """F3 (doc §4.2, exploratory judge): explanation_informativeness rungs, baseline vs
    explanation_contract per anchor, and the mean rung overall vs at matched explanation length
    (middle tercile of the pooled baseline+contract runs of the anchor, as ledgercore_prompt_version)."""
    dist, means, got = [], [], {}
    for mid in ANCHORS:
        sel = {p: [r for r in prs if r["model"] == mid and r["prompt"] == p and r["rung_inf"] is not None]
               for p in ("baseline", "explanation_contract")}
        cuts = sorted(r["expl_words"] for p in sel for r in sel[p])
        t1, t2 = cuts[len(cuts) // 3], cuts[2 * len(cuts) // 3]
        mid_t = {p: [r["rung_inf"] for r in sel[p] if t1 < r["expl_words"] <= t2] for p in sel}
        for p, lab in (("baseline", "baseline"), ("explanation_contract", "explanation contract")):
            c = collections.Counter(r["rung_inf"] for r in sel[p])
            dist.append((f"{NAME[mid]}, {lab}", [c[k] for k in range(4)]))
        allm = [mean(r["rung_inf"] for r in sel[p]) for p in sel]
        mm = [mean(mid_t[p]) for p in sel]
        means += [(f"{NAME[mid]}, todas as execuções", *allm), (f"{NAME[mid]}, comprimento igualado", *mm)]
        got[mid[:6]] = ["/".join(str(x) for x in d[1]) for d in dist[-2:]] + \
            [round(x, 2) for x in allm + mm] + [len(mid_t[p]) for p in sel]
    report("fig-lc-informatividade rungs base/contract, mean all base/contract, matched base/contract, "
           "matched n (doc §4.2)", got,
           {"claude": ["16/23/42/24", "3/2/35/68", 1.70, 2.56, 2.12, 2.15, 32, 39],
            "gpt-6-": ["4/67/21/14", "1/6/75/26", 1.42, 2.17, 1.43, 1.94, 37, 34]})
    F.rung_panels(dist, means, ["repete o código", "descreve o comportamento", "nomeia uma decisão",
                                "explica decisão não óbvia"], "fig-lc-informatividade",
                  ["(a) execuções por nível", "(b) nível médio"], split_legend=True)
    T.figure_tex("fig-lc-informatividade", "LedgerCore, \\texttt{explanation\\_contract}: níveis do "
                 "juiz MCQ de informatividade da explicação (exploratório)", "fig:lc-informatividade", notes=[
                     "Juiz exploratório: não passou na validação contra a anotação humana "
                     "(Seção~\\ref{sec:calibracao}). (a) Número de execuções em cada nível, de 0 "
                     "(repete o código) a 3 (explica uma decisão não óbvia). (b) Nível médio em todas as "
                     "execuções e no terço do meio do comprimento da explicação, calculado sobre as "
                     "execuções do \\texttt{baseline} e do \\texttt{explanation\\_contract} de cada "
                     "referência juntas, em que as duas versões têm explicações de tamanho parecido. "
                     "No Sonnet 5 a diferença desaparece com o comprimento igualado; no GPT-6 Luna, "
                     "se mantém."])


def fig_pairwise(prs):
    """F (doc §4.6, exploratory): pairwise informativeness judge, explanation_contract vs baseline
    per anchor: net win rate on all pairs, length-matched pairs, and the null and padding controls.
    Read from storage, no API call."""
    pw = json.loads((ROOT / "storage/pairwise/ledgercore_informativeness/summary.json")
                    .read_text())["explanation_contract"]
    groups, got = [], {}
    for mid in ANCHORS:
        m = pw[mid]["main"]
        vals = [("todos os pares", m["net_b"], False),
                ("pares de comprimento parecido", m["length_matched"]["net_b"], False),
                ("controle: baseline contra baseline", pw[mid]["null"]["net_b"], True),
                ("controle: paráfrase", pw[mid]["padding"]["net_b"], True)]
        groups.append((NAME[mid], vals))
        got[mid[:6]] = [round(v[1], 2) for v in vals] + [m["pairs"], m["length_matched"]["pairs"]]
    report("fig-lc-pareado net (main, length-matched, null, padding), pairs main / matched (doc §4.6)", got,
           {"claude": [0.70, 0.33, 0.14, 0.0, 105, 15], "gpt-6-": [0.36, 0.15, 0.03, 0.0, 105, 20]})
    F.net_dots(groups, "fig-lc-pareado", "saldo de vitórias sobre o baseline",
               "controle", legend=False, values=True)
    T.figure_tex("fig-lc-pareado", "LedgerCore: juiz pareado de informatividade, "
                 "\\texttt{explanation\\_contract} contra o \\texttt{baseline}, por referência",
                 "fig:lc-pareado", notes=[
                     "O juiz recebe as duas explicações do mesmo caso e da mesma execução, só a "
                     "prosa, sem rótulos nem a seção de convenções, e pergunta qual diz algo correto "
                     "sobre o código que não se vê lendo o código; responde nas duas ordens, e a "
                     "vitória só conta quando as duas concordam. Saldo = (vitórias da versão $-$ "
                     "vitórias do \\texttt{baseline}) / pares: $+1$ se a versão sempre vence, $0$ "
                     "se empatam. 105 pares por referência. Pares de comprimento parecido: diferença "
                     "de palavras abaixo de 25\\% (15 pares no Sonnet 5, 20 no GPT-6 Luna). "
                     "Controles: nulo, duas execuções do \\texttt{baseline}; paráfrase, a "
                     "explicação do \\texttt{baseline} contra ela mesma acrescida de uma paráfrase "
                     "dos passos do código (cerca de 100 palavras a mais sem informação nova), que "
                     "mede o viés de comprimento do juiz. Nos dois o saldo esperado é zero, e na "
                     "paráfrase o lado mais longo nunca venceu.",
                     "Juiz sem calibração humana: exploratório, descritivo, sem teste."])


def build():
    runs, meta = LB.load()
    for r in runs:
        r["task_only"] = r["passed"] or all(f in LP.STATIC for f in r["families"])
    prs = LP.load()
    order = case_order(meta, runs)
    fig_heatmap(runs, meta)
    fig_cost()
    fig_category(runs, meta)
    fig_pairs()
    tab_models(runs)
    tab_pairs()
    tab_category(runs, meta)
    fig_format(runs)
    tab_failures(runs)
    tab_appendix(runs, order)
    tab_anchors(runs)
    fig_delta(prs, meta)
    fig_versions(prs)
    tab_outcome(prs)
    tab_conventions(prs)
    cols = contract_stats(prs)
    fig_contract(cols)
    fig_informativeness(prs)
    fig_pairwise(prs)
    tab_contract(prs, cols)
    quadros(runs)
    quadro_datetime(prs)
