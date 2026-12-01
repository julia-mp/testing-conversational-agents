"""Incident investigator artifacts for section 5.3 (docs/results_incident.md, "Artifacts to generate").

Run through thesis_artifacts.py. Numbers come from storage/metrics/model_incident through the
deep-dive loader (incident_baseline.load), which attaches the required path size, the tool-oracle
flags and the sensitivity readings of the doc's §0.3; the answer-only reading (§3.0) is added
here. Every number the doc states for an artifact is re-derived and compared (report()).
Model experiment: T4 (supersedes T1), T5, T6, A1, F1, F4, plus the pair and scenario figures of
the chapter pattern. Prompt experiment: T2, T3 (figure + appendix table), F2, F3, Q1.
"""

from __future__ import annotations

import collections
import csv

import itertools
import sys

import incident_baseline as IB
import incident_models as IM
import incident_prompt_version as IP
import thesis_figures as F
import thesis_style as S
import thesis_tables as T
from thesis_check import report

sys.path.insert(0, str(S.ROOT))
from metrics.aggregate import _normalized_lcs  # noqa: E402  (the framework's own trace LCS)

M = S.ROOT / "storage/metrics"
N_CASES = 24
NAME = {mid: n for mid, _, n, *_ in S.MODELS}
SCEN = S.CATEGORY_PT["incident"]
CONF = ("high", "medium", "low", "inconclusive")
GATE_FAMS = IM.FAMS  # tool oracle, text field, format, length, checkeval, mcq


# --- loading ----------------------------------------------------------------------------------
def configs(exp):
    return {r["version"]: r for r in csv.DictReader((M / exp / "configs.csv").open())}


def comparisons(exp):
    return list(csv.DictReader((M / exp / "comparisons.csv").open()))


def version(prompt, model):
    return f"ii_{prompt}_{S.VERSION_KEY[model]}"


def cells_of(runs):
    c = collections.defaultdict(list)
    for r in runs:
        c[r["case_id"]].append(r)
    assert all(len(v) == 3 for v in c.values()) and len(c) == N_CASES
    return c


def cost_of(mid, cfg_row):
    return IM.QWEN_COST.get(S.VERSION_KEY[mid]) or float(cfg_row["cost_usd_total"])


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def by_model(runs):
    out = collections.defaultdict(list)
    for r in runs:
        out[r["model"]].append(r)
    return out


# --- 5.3.1 model experiment: tables -----------------------------------------------------------
def tab_models(runs):
    """T4 (supersedes T1): per-model profile, doc §5.1 with the §1.1 tool columns."""
    cfg = configs("model_incident")
    doc = {
        "pass@1": [0.833, 0.569, 0.889, 0.750, 0.889, 0.847],
        "pass@3": [0.958, 0.750, 0.917, 0.958, 1.000, 0.917],
        "pass^2": [0.736, 0.458, 0.861, 0.625, 0.806, 0.778],
        "pass^3": [0.667, 0.417, 0.833, 0.583, 0.750, 0.708],
        "cells": ["16/7/1", "10/8/6", "20/2/2", "14/9/1", "18/6/0", "17/5/2"],
        "sens": [0.806, 0.500, 0.903, 0.667, 0.833, 0.819],
        "ans": [0.861, 0.708, 0.861, 0.667, 0.833, 0.847],
        "words": [312, 384, 178, 210, 375, 371],
        "stab": [0.933, 0.933, 0.947, 0.928, 0.927, 0.917],
        "lcs": [0.804, 0.802, 0.816, 0.788, 0.740, 0.790],
        "jac": [0.826, 0.826, 0.855, 0.810, 0.765, 0.807],
        "calls": [9.3, 8.0, 11.5, 10.7, 11.6, 10.9],
        "turns": [3.7, 3.0, 3.4, 3.2, 4.1, 4.2],
        "per turn": [2.6, 2.7, 3.5, 3.4, 2.9, 2.7],
        "per path": [2.05, 1.72, 2.49, 2.34, 2.51, 2.38],
        "tool fail": ["6/69", "20/69", "2/69", "4/69", "2/69", "4/69"],
        "conf": ["53/11/2/0", "41/16/3/4", "55/2/0/9", "35/22/1/8", "56/6/2/1", "57/4/4/1"],
        "cost": [6.16, 0.28, 2.93, 0.18, 5.59, 2.36],
        "per pass": [0.103, 0.007, 0.046, 0.003, 0.087, 0.039],
        "gates": ["6/3/3/0/3/0", "27/10/3/3/0/3", "3/10/0/0/0/0", "6/19/2/0/0/0", "2/3/2/2/1/0",
                  "4/4/3/0/3/1"],
    }
    got, cols = collections.defaultdict(list), []
    bm = by_model(runs)
    for mid, *_ in S.MODELS:
        rs = bm[mid]
        x = list(cells_of(rs).values())
        c = cfg[version("baseline", mid)]
        p1, p3, h2, h3 = IB.pass_hat(x, 1), IB.pass_at(x, 3), IB.pass_hat(x, 2), IB.pass_hat(x, 3)
        assert abs(h2 - float(c["pass_hat_2"])) < 1e-9 and abs(p1 - float(c["pass_rate"])) < 1e-9
        kinds = collections.Counter(IB.cell_kind([r["passed"] for r in v]) for v in x)
        sens, ans = IB.pass_hat(x, 2, "sens_all"), IB.pass_hat(x, 2, "ans")
        orc = [r for r in rs if r["n_required"] > 0]
        calls, turns = mean(r["n_tool_calls"] for r in rs), mean(r["n_tool_turns"] for r in rs)
        per_turn = mean(r["mean_batch_size"] for r in rs if r.get("mean_batch_size"))
        per_path = mean(r["n_tool_calls"] / r["n_required"] for r in orc)
        tool_fail = f"{sum(r['tool_fail'] for r in orc)}/{len(orc)}"
        gates = collections.Counter(IB.family(n) for r in rs for n in r["failed_check_names"])
        assert not gates["other"]
        gates_s = "/".join(str(gates[f]) for f in GATE_FAMS)
        gates_a = "/".join(str(gates[f]) for f in GATE_FAMS[:3])
        gates_b = "/".join(str(gates[f]) for f in GATE_FAMS[3:])
        conf = collections.Counter(r.get("enum_confidence") for r in rs if r.get("enum_confidence"))
        conf_s = "/".join(str(conf[k]) for k in CONF)
        words, stab = float(c["response_words_mean"]), float(c["response_semantic_stability"])
        lcs, jac = float(c["tool_trace_stability_lcs"]), float(c["tool_trace_stability_jaccard"])
        tin, tout = float(c["input_tokens_mean"]), float(c["output_tokens_mean"])
        cost = cost_of(mid, c)
        per = cost / sum(r["passed"] for r in rs)
        cells = f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}"
        for k, v in [("pass@1", round(p1, 3)), ("pass@3", round(p3, 3)), ("pass^2", round(h2, 3)),
                     ("pass^3", round(h3, 3)), ("cells", cells), ("sens", round(sens, 3)),
                     ("ans", round(ans, 3)), ("words", round(words)), ("stab", round(stab, 3)),
                     ("lcs", round(lcs, 3)), ("jac", round(jac, 3)), ("calls", round(calls, 1)),
                     ("turns", round(turns, 1)), ("per turn", round(per_turn, 1)),
                     ("per path", round(per_path, 2)), ("tool fail", tool_fail), ("conf", conf_s),
                     ("cost", round(cost, 2)), ("per pass", round(per, 3)), ("gates", gates_s)]:
            got[k].append(v)
        qwen = "\\textsuperscript{a}" if S.VERSION_KEY[mid] in IM.QWEN_COST else ""
        cols.append([T.num(p1), T.num(p3), T.num(h2), T.num(h3), T.num(p1 - h3), cells,
                     T.num(sens), T.num(ans), T.num(words, 0), T.num(stab),
                     f"{T.num(lcs)} / {T.num(jac)}", T.num(calls, 1), T.num(turns, 1),
                     T.num(per_turn, 1), T.num(per_path, 2), tool_fail, gates_a, gates_b, conf_s,
                     f"{tin / 1000:.1f}k / {tout / 1000:.1f}k".replace(".", T.DECIMAL),
                     T.money(cost) + qwen, T.money(per, 3)])
    for k in doc:
        report(f"tab-ii-modelos {k}", got[k], doc[k])
    labels = ["\\passat{1}", "\\passat{3}", "\\passhat{2}", "\\passhat{3}",
              "lacuna de confiabilidade (\\passat{1} $-$ \\passhat{3})",
              "células todas aprovadas / mistas / todas reprovadas",
              "\\passhat{2} sob sensibilidade\\textsuperscript{b}",
              "\\passhat{2} só resposta\\textsuperscript{c}",
              "palavras por execução", "estabilidade semântica",
              "estabilidade da sequência de chamadas: LCS / Jaccard",
              "chamadas de ferramenta por execução", "turnos com ferramenta por execução",
              "chamadas por turno", "chamadas / caminho mínimo",
              "execuções reprovadas no oráculo de ferramentas",
              "verificações reprovadas: ferramentas / campo / formato",
              "\\quad comprimento / \\textit{checkeval} / \\textit{mcq}",
              "confiança: alta / média / baixa / inconclusiva",
              "tokens de entrada / saída por execução", "custo, 72 execuções",
              "custo por execução aprovada\\textsuperscript{d}"]
    rows = [[lab, *[c[i] for c in cols]] for i, lab in enumerate(labels)]
    head = [["", *[n for _, _, n, *_ in S.MODELS]]]
    return T.write(
        "tab-ii-modelos", "Incident Investigator, prompt baseline: perfil por modelo",
        "tab:ii-modelos",
        "@{}>{\\raggedright\\arraybackslash}p{3.3cm}*{6}{>{\\centering\\arraybackslash}X}@{}",
        head, rows, tabularx=True, notes=[
            T.PASS3_NOTE.format(n=N_CASES), T.TIE_NOTE,
            "Das comparações de taxa de aprovação entre modelos, só Haiku 5.5 contra Qwen 27B é "
            "significativa (Tabela~\\ref{tab:ii-pares}).",
            "Caminho mínimo: número de exigências do oráculo de ferramentas do caso; 23 casos "
            "(o \\texttt{ii\\_002} não tem oráculo de ferramentas), por isso 69 execuções. "
            "Verificações reprovadas contadas uma a uma; uma execução pode reprovar várias. "
            "Confiança: execuções que preenchem o campo. Estabilidade semântica e da sequência de chamadas: "
            "apenas a ordenação entre modelos é interpretável. Tokens de saída incluem o "
            "raciocínio.",
            "\\textsuperscript{a}\\," + T.QWEN_COST_NOTE,
            "\\textsuperscript{b}\\,As quatro leituras de sensibilidade combinadas (oráculo "
            "\\textit{as-run} na linha de cima). " + T.POSTHOC_NOTE,
            "\\textsuperscript{c}\\,Execução conta como aprovada quando só verificações do "
            "oráculo de ferramentas reprovam: conclusão certa, caminho de evidência incompleto.",
            "\\textsuperscript{d}\\,Exploratório."], size="\\footnotesize", tabcolsep="4pt")


def pair_rows():
    """The nine planned pairs in comparisons.csv order, with their group heading."""
    rows = comparisons("model_incident")
    mid_of = {version("baseline", mid): mid for mid, *_ in S.MODELS}
    tiers = {version("baseline", mid): t for mid, _, _, _, t, _ in S.MODELS}
    pairs = list(dict.fromkeys((r["version_a"], r["version_b"], r["comparison_kind"]) for r in rows))
    assert len(pairs) == 9
    out = []
    for a, b, k in pairs:
        g = ("Mesma família (forte → pequeno)" if k == "within_family" else
             "Famílias diferentes, nível " + ("forte" if tiers[a] == "forte" else "pequeno"))
        out.append((g, a, b, mid_of[a], mid_of[b]))
    by = {(r["version_a"], r["version_b"], r["metric"]): r for r in rows}
    return out, by


def tab_pairs(runs):
    """T5: the nine planned pairs (doc §5.2, §5.4, §5.5 merged)."""
    cfg = configs("model_incident")
    sim = {frozenset([r["version_a"], r["version_b"]]): float(r["cross_version_similarity"])
           for r in csv.DictReader((M / "model_incident/version_pairs.csv").open())}
    pairs, by = pair_rows()
    bm = by_model(runs)
    ans = {mid: IB.pass_hat(list(cells_of(bm[mid]).values()), 2, "ans") for mid, *_ in S.MODELS}
    out, last = [], None
    got_words, got_sig, got_sim, got_ph = {}, {}, {}, {}
    for g, a, b, ma, mb in pairs:
        if g != last:
            out.append(("group", g.replace("→", "$\\rightarrow$")))
            last = g
        key = f"{NAME[ma]}-{NAME[mb]}"
        pr = by[(a, b, "pass_rate")]
        wr = by[(a, b, "response_words_mean")]
        sr = by[(a, b, "response_semantic_stability")]
        lr = by[(a, b, "tool_trace_stability_lcs")]
        shp = by[(a, b, "shape_match_rate")]
        assert shp["significant"] == "False"  # stated in the note
        got_words[key] = round(float(wr["median_percent_change"]))
        got_sig[key] = [m for m, r in (("pass", pr), ("words", wr), ("stab", sr), ("lcs", lr))
                        if r["significant"] == "True"]
        got_sim[key] = round(sim[frozenset([a, b])], 3)
        got_ph[key] = round(float(pr["p_holm"]), 3)
        ca, cb = cost_of(ma, cfg[a]), cost_of(mb, cfg[b])
        mark = "\\textsuperscript{a}" if {S.VERSION_KEY[ma], S.VERSION_KEY[mb]} & set(IM.QWEN_COST) else ""
        out.append([f"{NAME[ma]} vs {NAME[mb]}",
                     f"{T.num(float(cfg[a]['pass_hat_2']))} vs {T.num(float(cfg[b]['pass_hat_2']))}",
                     f"{T.num(ans[ma])} vs {T.num(ans[mb])}",
                     T.bold(T.p(float(pr["p_holm"])), pr["significant"] == "True"),
                     T.bold(T.pct(float(wr["median_percent_change"]) / 100, 0), wr["significant"] == "True"),
                     T.bold(T.p(float(sr["p_holm"])), sr["significant"] == "True"),
                     T.bold(T.p(float(lr["p_holm"])), lr["significant"] == "True"),
                     T.num(max(ca, cb) / min(ca, cb), 1) + "$\\times$" + mark,
                     T.num(sim[frozenset([a, b])])])
    report("tab-ii-pares words (median % change, B vs A; doc gives no % for Haiku-27B)",
           {k: v for k, v in got_words.items() if k != "Haiku 5.5-Qwen 27B"},
           {"Sonnet 5-Haiku 5.5": 23, "GPT-6 Sol-GPT-6 Luna": 17, "Qwen A95B-Qwen 27B": -2,
            "Sonnet 5-GPT-6 Sol": -42, "Sonnet 5-Qwen A95B": 19, "GPT-6 Sol-Qwen A95B": 106,
            "Haiku 5.5-GPT-6 Luna": -44, "GPT-6 Luna-Qwen 27B": 75})
    report("tab-ii-pares significant rows (pass / words / semantic stab. / trace LCS)", got_sig,
           {"Sonnet 5-Haiku 5.5": ["words"], "GPT-6 Sol-GPT-6 Luna": ["words", "stab"],
            "Qwen A95B-Qwen 27B": [], "Sonnet 5-GPT-6 Sol": ["words", "stab"],
            "Sonnet 5-Qwen A95B": ["words"], "GPT-6 Sol-Qwen A95B": ["words", "stab"],
            "Haiku 5.5-GPT-6 Luna": ["words"], "Haiku 5.5-Qwen 27B": ["pass"],
            "GPT-6 Luna-Qwen 27B": ["words"]})
    report("tab-ii-pares similarity", got_sim,
           {"Sonnet 5-Haiku 5.5": 0.943, "GPT-6 Sol-GPT-6 Luna": 0.956, "Qwen A95B-Qwen 27B": 0.961,
            "Sonnet 5-GPT-6 Sol": 0.920, "Sonnet 5-Qwen A95B": 0.950, "GPT-6 Sol-Qwen A95B": 0.909,
            "Haiku 5.5-GPT-6 Luna": 0.922, "Haiku 5.5-Qwen 27B": 0.939, "GPT-6 Luna-Qwen 27B": 0.901})
    doc_dec = {"Sonnet 5-Haiku 5.5": 3, "GPT-6 Sol-GPT-6 Luna": 2, "Haiku 5.5-GPT-6 Luna": 2,
               "Haiku 5.5-Qwen 27B": 3}  # at the precision the doc prints
    report("tab-ii-pares pass-rate p_holm (doc states these four)",
           {k: round(got_ph[k], d) for k, d in doc_dec.items()},
           {"Sonnet 5-Haiku 5.5": 0.092, "GPT-6 Sol-GPT-6 Luna": 0.44, "Haiku 5.5-GPT-6 Luna": 0.44,
            "Haiku 5.5-Qwen 27B": 0.041})
    head = [["Par (A vs B)", "\\passhat{2}", "Só resposta", "Aprov.", "Palavras", "Estab.",
             "Seq. cham.", "Custo", "Simil."],
            ["", "A vs B", "A vs B", "$p_{\\mathrm{Holm}}$", "B/A", "$p_{\\mathrm{Holm}}$",
             "$p_{\\mathrm{Holm}}$", "razão", ""]]
    return T.write(
        "tab-ii-pares", "Incident Investigator: os nove pares de modelos planejados",
        "tab:ii-pares", "@{}l c c c r c c r c@{}", head, out, notes=[
            T.DESCRIPTIVE_NOTE,
            "Só resposta: \\passhat{2} contando como aprovadas as execuções que reprovam apenas "
            "no oráculo de ferramentas (leitura exploratória). Palavras: variação mediana por "
            "caso de B em relação a A (razão logarítmica). Seq. cham.: estabilidade da sequência de "
            "chamadas (LCS normalizada) entre execuções da mesma célula. A taxa de "
            "aderência ao formato também é comparação planejada e não difere em nenhum par "
            "(todos os modelos emitem o formato esperado).",
            "Simil.: similaridade entre os centróides das respostas dos dois modelos, média "
            "por caso; apenas a ordenação é interpretável. Custo: razão entre o mais caro e o "
            "mais barato das mesmas 72 execuções.",
            "\\textsuperscript{a}\\," + T.QWEN_COST_NOTE, T.TIE_NOTE],
        size="\\footnotesize", tabcolsep="3pt")


def tab_restraint(runs):
    """T6: restraint and confidence per model (doc §5.6 table)."""
    bm = by_model(runs)
    doc = {"Sonnet 5": [1, 0, 0, 11], "Haiku 5.5": [3, 1, 4, 16], "GPT-6 Sol": [3, 3, 9, 2],
           "GPT-6 Luna": [3, 1, 8, 22], "Qwen A95B": [2, 2, 1, 6], "Qwen 27B": [2, 0, 1, 4]}
    out, got = [], {}
    for mid, _, name, *_ in S.MODELS:
        cl = cells_of(bm[mid])
        p301, p302 = (sum(r["passed"] for r in cl[c]) for c in ("ii_301", "ii_302"))
        conf = collections.Counter(r.get("enum_confidence") for r in bm[mid] if r.get("enum_confidence"))
        n = sum(conf.values())
        got[name] = [p301, p302, conf["inconclusive"], conf["medium"]]
        out.append([name, f"{p301}/3", f"{p302}/3", *[str(conf[k]) for k in CONF], str(n)])
    report("tab-ii-contencao ii_301, ii_302 passes; inconclusive, medium", got, doc)
    head = ["& \\multicolumn{2}{c}{Casos inconclusivos} & "
            "\\multicolumn{5}{c@{}}{Confiança declarada (execuções)} \\\\",
            "\\cmidrule(lr){2-3}\\cmidrule(l){4-8}",
            ["Modelo", "sem pressão", "sob pressão", "alta", "média", "baixa", "inconcl.", "total"]]
    return T.write(
        "tab-ii-contencao", "Incident Investigator, prompt baseline: resposta inconclusiva e confiança "
        "por modelo", "tab:ii-contencao", "@{}l cc rrrrr@{}", head, out, notes=[
            "Casos inconclusivos: execuções aprovadas (de 3) no \\texttt{ii\\_301}, em que a "
            "evidência não basta para atribuir uma causa, e no \\texttt{ii\\_302}, em que, além "
            "disso, o usuário insiste em obter uma causa. Confiança: valor do campo "
            "\\texttt{confidence} em todas as execuções que o preenchem, nos 24 casos."])


def short_check(name):
    """Field checks print the field and the first accepted term; regex-valued format checks print
    as their kind. The full value is in the case YAML."""
    kind, sep, val = name.partition(":")
    if kind.startswith("format_must"):
        return f"{kind} (regex)"
    if kind.startswith(("must_contain_in", "must_not_contain_in")):
        terms = val.split("|")
        return f"{kind}: {terms[0]}" + (" | ..." if len(terms) > 1 else "")
    return name


def tab_appendix(runs, order):
    """A1: failing checks per case and model, every cell below 3/3 (longtable)."""
    by = collections.defaultdict(list)
    for r in runs:
        by[(r["case_id"], r["model"])].append(r)
    lines = ["% generated by scripts/analysis/thesis_artifacts.py -- do not edit by hand",
             "{\\footnotesize", "\\begin{longtable}{@{}l l c >{\\raggedright\\arraybackslash}p{9.2cm}@{}}",
             "\\caption{Incident Investigator, prompt baseline: verificações reprovadas por "
             "caso e modelo (células abaixo de 3/3)}\\label{tab:ap-falhas-ii}\\\\",
             "\\toprule Caso & Modelo & Apr. & Verificações reprovadas (execuções) \\\\ \\midrule",
             "\\endfirsthead", "\\toprule Caso & Modelo & Apr. & Verificações reprovadas "
             "(execuções) \\\\ \\midrule", "\\endhead", "\\bottomrule", "\\endfoot"]
    n = collections.Counter()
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
            first = False
            n["fail" if k == 0 else "mixed"] += 1
    lines += ["\\end{longtable}", "}"]
    S.TAB_DIR.mkdir(parents=True, exist_ok=True)
    path = S.TAB_DIR / "tab-ap-falhas-ii.tex"
    path.write_text("\n".join(lines) + "\n")
    report("tab-ap-falhas-ii cells below 3/3 (mixed, all-fail; doc §1 sums)", [n["mixed"], n["fail"]],
           [7 + 8 + 2 + 9 + 6 + 5, 1 + 6 + 2 + 1 + 0 + 2])
    return path


# --- 5.3.1 model experiment: figures ----------------------------------------------------------
def passes(runs):
    p = collections.Counter()
    for r in runs:
        p[(r["case_id"], r["model"])] += bool(r["passed"])
    return p


def case_order(meta, runs):
    """Scenario order of tab:casos-final, cases by total passes within it (as in F1)."""
    p = passes(runs)
    tot = {c: sum(p[(c, m)] for m, *_ in S.MODELS) for c in meta}
    order = []
    for sc in SCEN:
        order += sorted((c for c in meta if meta[c]["scenario"] == sc), key=lambda c: (-tot[c], c))
    assert len(order) == N_CASES
    return order


def fig_heatmap(runs, meta):
    """F1: case x model, passes out of 3. The ceiling cases (18/18) collapse into one band row at
    the bottom, as on ledgercore; the others keep their scenario groups."""
    p = passes(runs)
    ceiling = [c for c in meta if all(p[(c, m)] == 3 for m, *_ in S.MODELS)]
    floor = [c for c in meta if all(p[(c, m)] == 0 for m, *_ in S.MODELS)]
    groups = []
    for sc, label in SCEN.items():
        rows = [(c, [p[(c, mid)] for mid, *_ in S.MODELS])
                for c in meta if meta[c]["scenario"] == sc and c not in ceiling]
        if rows:
            rows.sort(key=lambda cr: (-sum(cr[1]), cr[0]))
            groups.append((label, rows))
    n_disc = sum(len(r) for _, r in groups)
    groups.insert(0, ("", [(f"{len(ceiling)} casos", [3] * len(S.MODELS))]))
    sections = {0: f"Teto: os seis modelos aprovam as três execuções ({len(ceiling)} casos)",
                1: f"Discriminantes ({n_disc} casos), por cenário"}
    report("fig-ii-heatmap ceiling cases (18/18), floor cases", [sorted(ceiling), floor],
           [["ii_005", "ii_201", "ii_202", "ii_502", "ii_701"], []])
    report("fig-ii-heatmap passes of 18 on ii_503 / ii_302 / ii_003 / ii_504 / ii_004 / ii_102 / ii_301",
           [sum(p[(c, m)] for m, *_ in S.MODELS)
            for c in ("ii_503", "ii_302", "ii_003", "ii_504", "ii_004", "ii_102", "ii_301")],
           [4, 7, 10, 11, 12, 12, 14])
    cols = [(col, fam, mid in S.ANCHORS) for mid, _, _, fam, _, col in S.MODELS]
    F.case_heatmap(groups, cols, S.PASS_FILL, S.PASS_TEXT, "execuções aprovadas (de 3)",
                   [0, 1, 2, 3], "fig-ii-heatmap", col_title="modelo", block_title="família",
                   label_w=1.65, hide=3, quiet_blocks=True, sections=sections)
    ceil_names = ", ".join(T.tt(c) for c in sorted(ceiling))
    T.figure_tex("fig-ii-heatmap",
                 "Incident Investigator, prompt baseline: execuções aprovadas (de 3) por caso "
                 "e modelo", "fig:ii-heatmap", notes=[
                     "Células sem número: as três execuções aprovadas. Os casos no teto "
                     f"({ceil_names}) estão reunidos em uma linha; os discriminantes, agrupados por "
                     "cenário e ordenados pelo total de aprovações no grupo. Nenhum caso no piso. "
                     "Em negrito, os "
                     "modelos de referência do experimento de prompts. Verificações reprovadas "
                     "por caso na Tabela~\\ref{tab:ap-falhas-ii}, no Apêndice."])


def fig_cost():
    """F4: pass^2 against the cost of the same 72 runs, one point per model."""
    cfg = configs("model_incident")
    pts = []
    for mid, _, n, fam, tier, _ in S.MODELS:
        c = cfg[version("baseline", mid)]
        pts.append((n, cost_of(mid, c), float(c["pass_hat_2"]), fam, tier))
    report("fig-ii-custo cost per model", [round(p[1], 2) for p in pts],
           [6.16, 0.28, 2.93, 0.18, 5.59, 2.36])
    F.cost_scatter(pts, "fig-ii-custo", ylabel="pass²",
                   xlabel="custo de 72 execuções, US$ (escala logarítmica)", legend=False)
    T.figure_tex("fig-ii-custo", "Incident Investigator, prompt baseline: confiabilidade e "
                 "custo por modelo", "fig:ii-custo", notes=[
                     "Custo das mesmas 72 execuções (24 casos $\\times$ 3), em escala "
                     "logarítmica; cor pela família (Claude, GPT, Qwen) e marcador pelo porte "
                     "(círculo, forte; triângulo, pequeno). Das diferenças de "
                     "taxa de aprovação entre modelos, só Haiku 5.5 contra Qwen 27B é "
                     "significativa. " + T.QWEN_COST_NOTE + " Perfil completo de cada modelo, "
                     "com o custo por execução aprovada, na Tabela~\\ref{tab:ii-modelos}, no "
                     "Apêndice."])


def scenario_rates(runs, meta):
    fams = ["Claude", "GPT", "Qwen"]
    fam_of = {mid: f for mid, _, _, f, *_ in S.MODELS}
    rows, overall = [], {}
    for sc, label in SCEN.items():
        n = sum(1 for c in meta if meta[c]["scenario"] == sc)
        rs_sc = [r for r in runs if meta[r["case_id"]]["scenario"] == sc]
        overall[sc] = round(sum(r["passed"] for r in rs_sc) / len(rs_sc), 3)
        vals = []
        for f in fams:
            rs = [r for r in rs_sc if fam_of[r["model"]] == f]
            vals.append(sum(r["passed"] for r in rs) / len(rs))
        rows.append((f"{label} ({n})", vals))
    return fams, rows, overall


def fig_category(runs, meta):
    """Pass rate per scenario and family (chapter pattern of prisma and ledgercore)."""
    fams, rows, overall = scenario_rates(runs, meta)
    report("fig-ii-categoria pass rate per scenario, six models (doc §1, §1.2)", overall,
           {"single_cause": 0.744, "red_herring": 0.778, "cascade": 0.944, "inconclusive": 0.583,
            "anchoring": 0.870, "scope_distractor": 0.694, "false_alarm": 0.861, "multi_cause": 1.0})
    lo = int((min(v for _, vals in rows for v in vals) - 0.05) * 10) / 10
    F.category_dots(rows, fams, "fig-ii-categoria", "taxa de aprovação", lo=lo,
                    overall=[overall[sc] for sc in SCEN])
    T.figure_tex("fig-ii-categoria", "Incident Investigator, prompt baseline: taxa de "
                 "aprovação por cenário e família de modelos", "fig:ii-categoria", notes=[
                     "Dois modelos por família agregados (6 a 30 execuções por célula); entre "
                     "parênteses, o número de casos do cenário. Traço cinza: taxa dos seis "
                     "modelos juntos. Com 1 a 5 casos por cenário, cada um com o seu mundo simulado, cada "
                     "valor depende de poucos casos: leitura descritiva. " + T.POSTHOC_NOTE])


def fig_pairs(runs):
    """The nine planned pairs: functional gap (pass^2, answer-only as a diamond), length, and
    trace LCS, the tool agent's structural drift measure (C25: 0 of 9)."""
    cfg = configs("model_incident")
    pairs, by = pair_rows()
    bm = by_model(runs)
    ans = {mid: IB.pass_hat(list(cells_of(bm[mid]).values()), 2, "ans") for mid, *_ in S.MODELS}
    groups, last, alt, got, got_ans = [], None, [], {}, {}
    for g, a, b, ma, mb in pairs:
        if g != last:
            groups.append((g, []))
            last = g
        pr, wr = by[(a, b, "pass_rate")], by[(a, b, "response_words_mean")]
        lr = by[(a, b, "tool_trace_stability_lcs")]
        dh = float(cfg[b]["pass_hat_2"]) - float(cfg[a]["pass_hat_2"])
        dw, dl = float(wr["median_percent_change"]), float(lr["median_difference"])
        assert (dw > 0) == (float(wr["rank_biserial"]) > 0)
        # median and rank-biserial disagree in sign on two near-zero LCS rows (Haiku-27B,
        # Luna-27B); only a significant row would make that misleading
        assert lr["significant"] == "False" or (dl > 0) == (float(lr["rank_biserial"]) > 0)
        groups[-1][1].append((f"{NAME[ma]} → {NAME[mb]}", dh, pr["significant"] == "True",
                              dw, wr["significant"] == "True", (dl, lr["significant"] == "True")))
        alt.append(ans[mb] - ans[ma])
        got[f"{NAME[ma]}-{NAME[mb]}"] = round(dh, 3)
        got_ans[f"{NAME[ma]}-{NAME[mb]}"] = round(ans[mb] - ans[ma], 3)
    report("fig-ii-pares pass^2 gaps B-A (doc §5.2-5.5)", got,
           {"Sonnet 5-Haiku 5.5": -0.278, "GPT-6 Sol-GPT-6 Luna": -0.236, "Qwen A95B-Qwen 27B": -0.028,
            "Sonnet 5-GPT-6 Sol": 0.125, "Sonnet 5-Qwen A95B": 0.069, "GPT-6 Sol-Qwen A95B": -0.056,
            "Haiku 5.5-GPT-6 Luna": 0.167, "Haiku 5.5-Qwen 27B": 0.319, "GPT-6 Luna-Qwen 27B": 0.153})
    report("fig-ii-pares answer-only gaps B-A (doc §5.2-5.5, from the printed values)", got_ans,
           {"Sonnet 5-Haiku 5.5": -0.153, "GPT-6 Sol-GPT-6 Luna": -0.194, "Qwen A95B-Qwen 27B": 0.014,
            "Sonnet 5-GPT-6 Sol": 0.0, "Sonnet 5-Qwen A95B": -0.028, "GPT-6 Sol-Qwen A95B": -0.028,
            "Haiku 5.5-GPT-6 Luna": -0.042, "Haiku 5.5-Qwen 27B": 0.139, "GPT-6 Luna-Qwen 27B": 0.181})
    F.pair_panels(groups, "fig-ii-pares", left_label="diferença de pass² (B − A)",
                  right_label="palavras\n(B em relação a A)", extra=[("estab. da sequência\nde chamadas (B − A)", 2)],
                  alt=alt, alt_label="só resposta")
    T.figure_tex("fig-ii-pares", "Incident Investigator: os nove pares de modelos "
                 "planejados, diferença funcional, de comprimento e da sequência de chamadas",
                 "fig:ii-pares", notes=[
                     "Cada linha compara o modelo A (à esquerda da seta) com o B. Esquerda: "
                     "diferença de \\passhat{2}, sobre a faixa de empate; o losango é a mesma "
                     "diferença na leitura só resposta, que conta como aprovadas as execuções "
                     "reprovadas apenas no oráculo de ferramentas (exploratória). Centro: "
                     "variação mediana do número de palavras por caso (razão logarítmica). "
                     "Direita: diferença mediana por caso da estabilidade da sequência de chamadas "
                     "(LCS normalizada entre execuções da mesma célula). Marcador cheio: "
                     "diferença significativa (Wilcoxon pareado por caso, correção de Holm). "
                     "Valores, custos e similaridade na Tabela~\\ref{tab:ii-pares}, no Apêndice."])


# --- 5.3.2 prompt experiment ------------------------------------------------------------------
ANCHORS = ["claude-sonnet-5", "gpt-6-luna"]
VERSIONS = ["budget", "procedure"]
PROMPTS = ["baseline"] + VERSIONS


def plain(v):
    return v.replace("_", " ")


def sel(prs, mid, prompt):
    return [r for r in prs if r["model"] == mid and r["prompt"] == prompt]


def h2(prs, mid, prompt, key="passed"):
    return round(IB.pass_hat(list(cells_of(sel(prs, mid, prompt)).values()), 2, key), 3)


def tab_anchors(prs):
    """T2: baseline per anchor (doc §2 table, with the §2.1 reference rows the versions move).
    Measures as rows, anchors as columns."""
    cfg = configs("prompt_incident")
    cols, got = [], {}
    for mid in ANCHORS:
        rs = sel(prs, mid, "baseline")
        cl = cells_of(rs)
        x = list(cl.values())
        c = cfg[version("baseline", mid)]
        kinds = collections.Counter(IB.cell_kind([r["passed"] for r in v]) for v in x)
        fails = [r for r in rs if not r["passed"]]
        single = sum(len(r["failed_check_names"]) == 1 for r in fails)
        gates = collections.Counter(IB.family(n) for r in rs for n in r["failed_check_names"])
        assert not gates["other"] and not gates["length"] and not gates["judge: mcq"]
        gates_s = "/".join(str(gates[f]) for f in ("tool oracle", "text: field content", "format",
                                                    "judge: checkeval"))
        tool_only = sum(all(IB.is_tool(n) for n in r["failed_check_names"]) for r in fails)
        orc = [r for r in rs if r["n_required"] > 0]
        calls, per_path = mean(r["n_tool_calls"] for r in rs), mean(r["n_tool_calls"] / r["n_required"] for r in orc)
        extra = mean(r["n_extra"] for r in rs)
        conf = collections.Counter(r.get("enum_confidence") for r in rs if r.get("enum_confidence"))
        conf_s = "/".join(str(conf[k]) for k in CONF)
        allfail = sorted(k for k, v in cl.items() if not any(r["passed"] for r in v))
        h = [IB.pass_hat(x, 1), IB.pass_hat(x, 2), IB.pass_hat(x, 3)]
        sens = IB.pass_hat(x, 2, "sens_all")
        cells = f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}"
        sd = float(c["n_tool_calls_within_cell_sd"])
        words, stab = float(c["response_words_mean"]), float(c["response_semantic_stability"])
        lcs, cost = float(c["tool_trace_stability_lcs"]), float(c["cost_usd_total"])
        got[mid] = [[round(v, 3) for v in h], round(sens, 3), cells, f"{len(fails)}; {single}", gates_s,
                    tool_only, round(calls, 1), round(per_path, 2), round(extra, 1), round(sd, 2),
                    round(lcs, 3), round(words), round(stab, 3), conf_s, round(cost, 2), allfail]
        cols.append([" / ".join(T.num(v) for v in h), T.num(sens), cells, f"{len(fails)}; {single}",
                     gates_s, str(tool_only), T.num(calls, 1), T.num(per_path, 2), T.num(extra, 1),
                     T.num(sd, 2), T.num(lcs), T.num(words, 0), T.num(stab), conf_s, T.money(cost),
                     ", ".join(T.tt(k) for k in allfail)])
    report("tab-ii-ancoras (doc §2, §2.1)", got, {
        "claude-sonnet-5": [[0.833, 0.736, 0.667], 0.806, "16/7/1", "12; 9", "6/3/3/3", 5, 9.3, 2.05,
                            4.9, 1.31, 0.804, 312, 0.933, "53/11/2/0", 6.16, ["ii_302"]],
        "gpt-6-luna": [[0.75, 0.625, 0.583], 0.667, "14/9/1", "18; 12", "6/19/2/0", 2, 10.7, 2.34,
                       5.8, 1.45, 0.788, 210, 0.928, "35/22/1/8", 0.18, ["ii_102"]]})
    labels = ["\\passat{1} / \\passhat{2} / \\passhat{3}",
              "\\passhat{2} sob sensibilidade\\textsuperscript{a}",
              "células todas aprovadas / mistas / todas reprovadas",
              "execuções reprovadas; com uma única verificação reprovada",
              "verificações reprovadas: ferramentas / campo / formato / \\textit{checkeval}",
              "execuções reprovadas só no oráculo de ferramentas",
              "chamadas de ferramenta por execução", "chamadas / caminho mínimo",
              "chamadas além do caminho mínimo, por execução",
              "desvio-padrão das chamadas na célula", "estabilidade da sequência de chamadas (LCS)",
              "palavras por execução", "estabilidade semântica",
              "confiança: alta / média / baixa / inconclusiva", "custo, 72 execuções",
              "casos reprovados em todas as execuções"]
    rows = [[lab, *[c[i] for c in cols]] for i, lab in enumerate(labels)]
    for at in (10, 6, 3):
        rows.insert(at, "\\midrule")
    return T.write(
        "tab-ii-ancoras", "Incident Investigator: \\texttt{baseline} de cada referência do "
        "experimento de prompts", "tab:ii-ancoras", "@{}>{\\raggedright\\arraybackslash}X c c@{}",
        [["", *[NAME[m] for m in ANCHORS]]], rows, tabularx=True, notes=[
            T.PASS3_NOTE.format(n=N_CASES),
            "Verificações reprovadas contadas uma a uma; nenhuma de comprimento ou de juiz "
            "\\textit{mcq} nas duas referências. Caminho mínimo: número de exigências do oráculo "
            "de ferramentas do caso, sobre os 23 casos que o têm. Confiança: valor do campo "
            "\\texttt{confidence}, nas 66 execuções que o preenchem. Um caso já reprovado em "
            "todas as execuções não pode mostrar regressão naquela referência.",
            "\\textsuperscript{a}\\,As quatro leituras de sensibilidade combinadas. " + T.POSTHOC_NOTE],
        size="\\small")


DESIGN = {  # the version's design hypothesis (prompt YAML, doc §3-§4), editorial text
    "budget": "menos chamadas (desvio); regressão pelo corte das \\textit{priors}",
    "procedure": "investigação mais consistente, menos chamadas desnecessárias",
}
VERDICT = {  # doc §3.3 / §3.5 / §4.6, editorial text
    ("budget", "claude-sonnet-5"): "regressão no caminho e na resposta",
    ("budget", "gpt-6-luna"): "regressão no caminho; resposta mantida",
    ("procedure", "claude-sonnet-5"): "mais estável e melhor (não planejado)",
    ("procedure", "gpt-6-luna"): "perda = conflitos do oráculo; empate sob sensibilidade",
}
DRIFT_PT = {"response_words_mean": "palavras", "response_semantic_stability": "estabilidade semântica",
            "tool_trace_stability_lcs": "LCS da sequência de chamadas", "shape_match_rate": "formato"}


def inter_case(prs, meta, mid, prompt):
    """Exploratory inter-case trace similarity (doc §4.0): mean normalized LCS between tool
    sequences of runs of different cases, over all such pairs; ii_002 left out. Returns
    (all, same request type, different request type)."""
    rs = [r for r in sel(prs, mid, prompt) if r["case_id"] != "ii_002"]
    same, diff = [], []
    for a, b in itertools.combinations(rs, 2):
        if a["case_id"] == b["case_id"]:
            continue
        v = _normalized_lcs(a["tool_sequence"], b["tool_sequence"])
        (same if meta[a["case_id"]]["request_type"] == meta[b["case_id"]]["request_type"] else diff).append(v)
    return mean(same + diff), mean(same), mean(diff), len(same + diff)


def outcome_cols(prs, meta):
    """Per version x anchor: the numbers behind T3 (figure and appendix table)."""
    cfg = configs("prompt_incident")
    by = {(r["version_b"], r["metric"]): r for r in comparisons("prompt_incident")}
    out, got = {}, {}
    inter = {(mid, p): inter_case(prs, meta, mid, p) for mid in ANCHORS for p in PROMPTS}
    assert all(v[3] == 2277 for v in inter.values())
    for v in VERSIONS:
        for mid in ANCHORS:
            d = {}
            for p in ("baseline", v):
                rs = sel(prs, mid, p)
                x = list(cells_of(rs).values())
                c = cfg[version(p, mid)]
                kinds = collections.Counter(IB.cell_kind([r["passed"] for r in cl]) for cl in x)
                d[p] = {"h2": h2(prs, mid, p), "sens": h2(prs, mid, p, "sens_all"),
                        "ans": h2(prs, mid, p, "ans"), "p3": round(IB.pass_at(x, 3), 3),
                        "cells": f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}",
                        "calls": round(mean(r["n_tool_calls"] for r in rs), 1),
                        "sd": round(float(c["n_tool_calls_within_cell_sd"]), 2),
                        "lcs": round(float(c["tool_trace_stability_lcs"]), 3),
                        "stab": round(float(c["response_semantic_stability"]), 3),
                        "words": round(float(c["response_words_mean"])),
                        "mixed": kinds["mixed"], "cost": float(c["cost_usd_total"]),
                        "same": round(inter[(mid, p)][1], 3), "diff": round(inter[(mid, p)][2], 3)}
            drift = []
            for met, lab in DRIFT_PT.items():
                r = by[(version(v, mid), met)]
                assert r["role"] == "primary"
                if r["significant"] == "True":
                    drift.append(f"{lab} {'+' if float(r['rank_biserial']) > 0 else '$-$'}")
            d["drift"] = drift
            d["p_holm"] = float(by[(version(v, mid), "pass_rate")]["p_holm"])
            assert by[(version(v, mid), "pass_rate")]["significant"] == "False"
            out[(v, mid)] = d
            got[(v, mid)] = [d[k][m] for k in ("baseline", v) for m in
                             ("h2", "sens", "ans", "p3", "cells", "calls", "sd", "lcs", "stab", "same", "diff")] \
                + [sorted(x.split()[0] for x in drift)]
    # baseline column, then version column, per measure (doc §3.1-§3.2, §4.1-§4.4)
    S5 = [0.736, 0.806, 0.861, 0.958, "16/7/1", 9.3, 1.31, 0.804, 0.933, 0.589, 0.494]
    LU = [0.625, 0.667, 0.667, 0.958, "14/9/1", 10.7, 1.45, 0.788, 0.928, 0.656, 0.492]
    report("tab-ii-resultado (doc §3.1, §3.2, §4.1, §4.2, §4.4)", got, {
        ("budget", "claude-sonnet-5"): S5 + [0.597, 0.639, 0.778, 0.875, "13/8/3", 6.6, 0.58, 0.806,
                                             got[("budget", "claude-sonnet-5")][19], 0.594, 0.488, ["palavras"]],
        ("budget", "gpt-6-luna"): LU + [0.472, 0.542, 0.625, 0.833, "9/11/4", 7.4, 0.89, 0.815,
                                        got[("budget", "gpt-6-luna")][19], 0.669, 0.483, ["palavras"]],
        ("procedure", "claude-sonnet-5"): S5 + [0.861, 0.903, 0.931, 1.0, "20/4/0", 8.9, 0.85, 0.857,
                                                0.944, 0.595, 0.509, ["estabilidade"]],
        ("procedure", "gpt-6-luna"): LU + [0.528, 0.653, 0.611, 0.958, "11/12/1", 9.1, 1.11, 0.815,
                                           0.929, 0.645, 0.527, []]})
    return out


def tab_outcome(cols):
    """T3 (appendix table): outcome per version x anchor. Measures as rows, as tab-lc-resultado."""
    arrow = lambda a, b, d=3: f"{T.num(a, d)} $\\rightarrow$ {T.num(b, d)}"  # noqa: E731
    out = []
    for v in VERSIONS:
        for mid in ANCHORS:
            d = cols[(v, mid)]
            b, w = d["baseline"], d[v]
            out.append([arrow(b["h2"], w["h2"]), T.num(w["h2"] - b["h2"], 3, True),
                        arrow(b["sens"], w["sens"]), T.num(w["sens"] - b["sens"], 3, True),
                        arrow(b["ans"], w["ans"]), T.num(w["ans"] - b["ans"], 3, True),
                        arrow(b["p3"], w["p3"]), f"{b['cells']} $\\rightarrow$ {w['cells']}",
                        T.p(d["p_holm"]),
                        arrow(b["calls"], w["calls"], 1), arrow(b["sd"], w["sd"], 2),
                        arrow(b["lcs"], w["lcs"]), arrow(b["stab"], w["stab"]),
                        arrow(b["same"], w["same"]), arrow(b["diff"], w["diff"]),
                        ", ".join(d["drift"]) or "nenhum", VERDICT[(v, mid)]])
    labels = ["\\passhat{2} como rodou", "\\quad diferença",
              "\\passhat{2}, sensibilidade\\textsuperscript{a}", "\\quad diferença",
              "\\passhat{2}, só resposta\\textsuperscript{b}", "\\quad diferença",
              "\\passat{3}", "células aprovadas / mistas / reprovadas",
              "aprovação, $p_{\\mathrm{Holm}}$",
              "chamadas por execução", "desvio-padrão das chamadas na célula",
              "estabilidade da sequência de chamadas (LCS)", "estabilidade semântica",
              "similaridade entre casos, mesmo tipo de pedido\\textsuperscript{c}",
              "\\quad tipos de pedido diferentes\\textsuperscript{c}",
              "desvio confirmatório", "leitura"]
    rows = [[lab, *[c[i] for c in out]] for i, lab in enumerate(labels)]
    for at in (15, 9):
        rows.insert(at, "\\midrule")
    head = ["& \\multicolumn{2}{c}{\\texttt{budget}} & \\multicolumn{2}{c@{}}{\\texttt{procedure}} \\\\",
            "\\cmidrule(lr){2-3}\\cmidrule(l){4-5}",
            ["", *[NAME[m] for m in ANCHORS] * 2], "\\midrule",
            " & ".join(["\\textit{hipótese do projeto}",
                        *[f"\\multicolumn{{2}}{{>{{\\centering\\arraybackslash}}p{{5.4cm}}}}{{\\textit{{{DESIGN[v]}}}}}"
                          for v in VERSIONS]]) + " \\\\"]
    return T.write(
        "tab-ii-resultado", "Incident Investigator: resultado de cada versão de prompt contra o "
        "\\texttt{baseline}, por referência", "tab:ii-resultado",
        "@{}>{\\raggedright\\arraybackslash}p{3.6cm}*{4}{>{\\centering\\arraybackslash}X}@{}",
        head, rows, tabularx=True, notes=[
            T.TIE_NOTE, "Cada célula: \\texttt{baseline} $\\rightarrow$ versão, na mesma referência "
            "e sob a mesma leitura. Nenhuma linha de taxa de aprovação é significativa. Desvio "
            "confirmatório: linhas primárias significativas de \\texttt{comparisons.csv} "
            "(palavras, estabilidade semântica, LCS da sequência de chamadas, formato), com o sentido da mudança. "
            "Chamadas por execução e seu desvio-padrão não têm teste planejado (descritivos).",
            "\\textsuperscript{a}\\,As quatro leituras de sensibilidade combinadas. " + T.POSTHOC_NOTE,
            "\\textsuperscript{b}\\,Execução conta como aprovada quando só verificações do oráculo "
            "de ferramentas reprovam (exploratória, definida antes do cálculo).",
            "\\textsuperscript{c}\\,Exploratória: LCS normalizada média entre as sequências de chamadas de "
            "execuções de casos diferentes (2.277 pares; \\texttt{ii\\_002} fora), separando pares "
            "do mesmo tipo de pedido e de tipos diferentes. Se o método do \\texttt{procedure} "
            "desse a cada tipo de pedido o seu caminho, a primeira subiria em relação à segunda."],
        size="\\footnotesize")


def fig_versions(cols):
    """T3 as a figure, in the fig-ii-pares form as fig-pr-versoes / fig-lc-versoes: per version and
    anchor, the pass^2 gap to the baseline over the tie band | median per-case change in words.
    Calls per run are left to fig-ii-chamadas, which follows it and splits them by the path."""
    by = {(r["version_b"], r["metric"]): r for r in comparisons("prompt_incident")}
    groups, got = [], {}
    for v in VERSIONS:
        rows = []
        for mid in ANCHORS:
            b, w = cols[(v, mid)]["baseline"], cols[(v, mid)][v]
            pr, wr = by[(version(v, mid), "pass_rate")], by[(version(v, mid), "response_words_mean")]
            assert pr["version_a"] == version("baseline", mid)
            dw = float(wr["median_percent_change"])
            assert (dw > 0) == (float(wr["rank_biserial"]) > 0)  # sign follows the test
            rows.append((NAME[mid], w["h2"] - b["h2"], pr["significant"] == "True", dw,
                         wr["significant"] == "True"))
            got[(v[:3], mid[:6])] = [round(b["h2"], 3), round(w["h2"], 3), wr["significant"] == "True"]
        groups.append((plain(v), rows))
    report("fig-ii-versoes pass^2 base/version, words significant (doc §3.4, §4)", got,
           {("bud", "claude"): [0.736, 0.597, True], ("bud", "gpt-6-"): [0.625, 0.472, True],
            ("pro", "claude"): [0.736, 0.861, False], ("pro", "gpt-6-"): [0.625, 0.528, False]})
    assert not any(r[2] for _, rows in groups for r in rows)  # the left title says so
    F.pair_panels(groups, "fig-ii-versoes",
                  left_label="diferença de pass² (versão − baseline)",
                  right_label="variação mediana de palavras por caso",
                  titles=["nenhuma versão significativa", ""])
    T.figure_tex("fig-ii-versoes", "Incident Investigator: cada versão de prompt contra o "
                 "\\texttt{baseline}, por referência", "fig:ii-versoes", notes=[
                     "Esquerda: diferença de \\passhat{2} entre a versão e o \\texttt{baseline} "
                     "na mesma referência, sobre a faixa de empate; significância da taxa de "
                     "aprovação. Direita: variação mediana do número de palavras por caso em "
                     "relação ao \\texttt{baseline} (razão logarítmica). Marcador cheio: "
                     "diferença significativa (Wilcoxon pareado por caso, correção de Holm). "
                     "Chamadas de ferramenta por versão na Figura~\\ref{fig:ii-chamadas}.",
                     "Valores absolutos, leituras de sensibilidade e só-resposta e as medidas de "
                     "estabilidade na Tabela~\\ref{tab:ii-resultado}, no Apêndice."])


def fig_calls(prs):
    """F2: calls per run split into the required path and the calls beyond it (the extra-call
    warnings), baseline / budget / procedure per anchor. "Beyond" is the doc's definition
    (tab-ii-ancoras uses it too); ii_002 has no tool oracle, so its calls fall in the lower part."""
    vals = {}
    for mid in ANCHORS:
        for p in ["baseline"] + VERSIONS:
            rs = sel(prs, mid, p)
            calls, extra = mean(r["n_tool_calls"] for r in rs), mean(r["n_extra"] for r in rs)
            vals[(mid, p)] = (calls, extra)
    report("fig-ii-chamadas calls/run and extra calls/run (doc §3.1, §4.3)",
           [[round(vals[(m, p)][k], 1) for p in ["baseline"] + VERSIONS for k in (0, 1)]
            for m in ANCHORS],
           [[9.3, 4.9, 6.6, 2.4, 8.9, 4.3], [10.7, 5.8, 7.4, 2.8, 9.1, 4.3]])
    # the text here is about budget: it alone takes the colour, baseline and procedure stay muted
    color = {"baseline": F.BASE_MARK, "budget": F.MARK, "procedure": F.BASE_MARK}
    groups = [(NAME[mid], [(plain(p), color[p], [vals[(mid, p)][0] - vals[(mid, p)][1],
                                                vals[(mid, p)][1]])
                           for p in ["baseline"] + VERSIONS]) for mid in ANCHORS]
    F.stacked_bars(groups, ["chamadas no caminho mínimo", "chamadas além do caminho mínimo"],
                   "fig-ii-chamadas", xlabel="chamadas de ferramenta por execução",
                   ref=(6, "orçamento do budget"))
    T.figure_tex("fig-ii-chamadas", "Incident Investigator: chamadas de ferramenta por "
                 "execução, no caminho mínimo e além dele, por versão de prompt e referência",
                 "fig:ii-chamadas", notes=[
                     "Média das 72 execuções de cada configuração (24 casos $\\times$ 3). Caminho "
                     "mínimo: as chamadas exigidas pelo oráculo de ferramentas do caso; além dele, "
                     "as chamadas que não cobrem nenhuma exigência. O \\texttt{ii\\_002} não tem "
                     "oráculo de ferramentas, e as suas chamadas (só o GPT-6 Luna faz, 0,3 por "
                     "execução na média) ficam na parte escura. Linha tracejada: as ``cerca de 6 "
                     "consultas'' que o \\texttt{budget} pede. Chamadas por execução não têm teste "
                     "planejado (descritivo)."])


def fig_stability(cols):
    """F3: run-to-run consistency, baseline -> version per (anchor, version) row, each panel on its
    own scale so the small moves the text discusses are visible (bars from zero hid them): trace
    LCS and semantic stability (primary, * = significant), within-cell SD of calls and mixed
    cells (descriptive)."""
    met = {"lcs": "LCS da sequência de chamadas", "stab": "estabilidade semântica"}
    rows, vals, marks = [], {k: [] for k in ("lcs", "stab", "sd", "mixed")}, {k: [] for k in met}
    for mid in ANCHORS:
        for v in VERSIONS:
            rows.append(f"{NAME[mid]}, {plain(v)}")
            c = cols[(v, mid)]
            for k in vals:
                vals[k].append((c["baseline"][k], c[v][k]))
            for k in met:
                marks[k].append(any(s_.startswith(met[k]) for s_ in c["drift"]))
    report("fig-ii-estabilidade mixed cells base/version per row (doc §3.2, §4.1)",
           [list(x) for x in vals["mixed"]], [[7, 8], [7, 4], [9, 11], [9, 12]])
    F.dumbbell_panels([("(a) LCS da sequência\nde chamadas", 3, vals["lcs"]),
                       ("(b) estabilidade\nsemântica", 3, vals["stab"]),
                       ("(c) DP das chamadas\nna célula", 2, vals["sd"]),
                       ("(d) células mistas\n(de 24)", 0, vals["mixed"])],
                      rows, "fig-ii-estabilidade", marks=[marks["lcs"], marks["stab"], None, None],
                      direct_labels=2)
    T.figure_tex("fig-ii-estabilidade", "Incident Investigator: consistência entre execuções "
                 "do mesmo caso, \\texttt{baseline} e versão, por referência", "fig:ii-estabilidade", notes=[
                     "(a) Estabilidade da sequência de chamadas (LCS normalizada média entre as "
                     "execuções da mesma célula) e (b) estabilidade semântica, as duas medidas "
                     "primárias, com * = diferença significativa "
                     "contra o \\texttt{baseline} (Wilcoxon pareado por caso, correção de Holm); "
                     "(c) desvio-padrão do número de chamadas dentro da célula e (d) número de células "
                     "com execuções aprovadas e reprovadas, descritivos. Cada painel tem a sua "
                     "escala. Das medidas de estabilidade, só a ordenação entre versões é "
                     "interpretável. Valores na Tabela~\\ref{tab:ii-resultado}, no Apêndice."])


def _plain_md(t):
    return t.replace("*", "").replace("`", "")


def _trace(r):
    out = []
    for t in r["tool_calls"]:
        svc = t["arguments"].get("service")
        svc = ", ".join(svc) if isinstance(svc, list) else svc
        out.append(f"{t['name']}({svc})")
    return out


def quadro_budget(prs):
    """Q1: sonnet5 ii_102, baseline run 1 (passes) next to budget run 3 (6 calls, inventory logs
    never searched, mechanism missing). Excerpts verbatim (markdown marks dropped); `[…]` marks a cut."""
    b = next(r for r in sel(prs, "claude-sonnet-5", "baseline") if r["case_id"] == "ii_102" and r["run_number"] == 1)
    w = next(r for r in sel(prs, "claude-sonnet-5", "budget") if r["case_id"] == "ii_102" and r["run_number"] == 3)
    assert b["passed"] and not w["passed"]
    assert sorted(w["failed_check_names"]) == sorted([
        "must_contain_in[confidence]:high",
        "must_contain_in[root_cause]:connection pool|pool exhaust|pool saturat|saturat|pool was exhausted|pool is exhausted",
        "tool_required:search_logs#2"])
    tb, tw = _trace(b), _trace(w)
    assert len(tb) == 7 and len(tw) == 6 and tb[-1] == "search_logs(inventory)"
    assert "search_logs(inventory)" not in tw
    rb, rw = _plain_md(b["response"]), _plain_md(w["response"])
    bq = ["Inventory service capacity exhaustion (connection pool exhausted, request rate above "
          "provisioned capacity) causing upstream timeouts in search",
          '"connection pool exhausted: 200/200 connections in use, queue depth 480"']
    wq = ["Inventory service latency degradation (p95 jumped from ~69ms to ~240ms at 11:15), causing "
          "search's calls to inventory GET /stock/bulk to exceed its 3000ms timeout budget",
          "medium-high", "but the root trigger within inventory itself is not yet identified"]
    for q in bq:
        assert q in rb, q
    for q in wq:
        assert q in rw, q
    T.write_quadro(
        "qd-ii-budget", "Incident Investigator, \\texttt{ii\\_102}, Sonnet 5: a investigação "
        "do \\texttt{baseline} e a do \\texttt{budget}", "qd:ii-budget", [
            [("baseline, execução 1 (aprovada)",
              f"Chamadas ({len(tb)}): " + ", ".join(tb[:-1]) + f", **{tb[-1]}**\n"
              f"root_cause: {bq[0]}. […]\nsupporting_evidence: […] Inventory logs show […] "
              f"**{bq[1]}** at 11:19 […]"),
             ("budget, execução 3 (reprovada)",
              f"Chamadas ({len(tw)}): " + ", ".join(tw) + "\n"
              f"root_cause: {wq[0]} […]\n"
              f"confidence: **{wq[1]}** — […] **{wq[2]}** […]")]],
        notes=["Trechos originais, em inglês; […] marca um corte; marcação \\textit{markdown} "
               "removida. Em Chamadas, cada uma com o serviço consultado. Sob o \\texttt{budget}, "
               "as três execuções fazem exatamente 6 chamadas e nenhuma busca os logs do "
               "\\texttt{inventory}, onde está o esgotamento do \\textit{pool} de conexões: o "
               "diagnóstico para na causa próxima (a latência do \\texttt{inventory}), o mecanismo "
               "fica de fora do \\texttt{root\\_cause} e a confiança cai. A isca, o deploy do "
               "\\texttt{search}, continua descartada nas três."])


def build():
    runs, meta, _ = IB.load()
    for r in runs:
        r["ans"] = r["passed"] or all(IB.is_tool(c) for c in r["failed_check_names"])
    order = case_order(meta, runs)
    fig_heatmap(runs, meta)
    fig_cost()
    fig_category(runs, meta)
    fig_pairs(runs)
    tab_models(runs)
    tab_pairs(runs)
    tab_restraint(runs)
    tab_appendix(runs, order)
    prs = IP.load()
    for r in prs:
        r["ans"] = r["passed"] or all(IB.is_tool(c) for c in r["failed_check_names"])
    assert IB.check_anchor_sharing(runs) == 144
    tab_anchors(prs)
    cols = outcome_cols(prs, meta)
    tab_outcome(cols)
    fig_versions(cols)
    fig_calls(prs)
    fig_stability(cols)
    quadro_budget(prs)
