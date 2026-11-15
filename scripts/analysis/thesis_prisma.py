"""Prisma artifacts for section 5.2 (docs/results_prisma.md, "Artifacts to generate").

Run through thesis_artifacts.py. Numbers come from storage/metrics/{model,prompt}_prisma; the
baseline loader and the case metadata come from prisma_baseline.py, the pass^k / pass@k
estimators from incident_baseline.py (the same functions the other deep-dive scripts use).
Every number the doc states for an artifact is re-derived here and compared (report()).
"""

from __future__ import annotations

import collections
import csv
import json
from pathlib import Path

import prisma_baseline
import thesis_figures as F
import thesis_style as S
import thesis_tables as T
from incident_baseline import cell_kind, pass_at, pass_hat
from thesis_check import report

ROOT = Path(__file__).resolve().parents[2]
M = ROOT / "storage/metrics"
N_CASES = 32
ANCHORS = ["claude-sonnet-5", "gpt-6-luna"]
VERSIONS = ["engagement_push", "brevity_pass", "house_voice"]  # chapter order (doc §3-§5)
# Qwen costs are not stored per run (OpenRouter): run-log totals of
# model_prisma_qwen_20261019_184507 (memory experiment-run-status), as in the other agents' scripts.
QWEN_COST = {"qwen/qwen3.8-2.4t-a95b": 3.64, "qwen/qwen3.8-27b": 1.23}

ADDITION = ["checkeval:core_no_invented_specifics", "checkeval:core_headline_supported_by_body",
            "checkeval:core_claim_strength_matches_design", "checkeval:core_attributed_not_asserted"]
WARNING_PT = {"length_over_budget:body": "corpo acima do limite",
              "checkeval:core_plain_language": "linguagem simples"}


# --- loading ----------------------------------------------------------------------------------
def configs(exp):
    return {r["version"]: r for r in csv.DictReader((M / exp / "configs.csv").open())}


def comparisons(exp):
    return list(csv.DictReader((M / exp / "comparisons.csv").open()))


def prompt_runs():
    rs = [json.loads(line) for line in (M / "prompt_prisma/runs.jsonl").open()]
    for r in rs:
        r["passed_nocav"] = r["passed"] or all(prisma_baseline.is_caveat(c)
                                               for c in r["failed_check_names"])
    return rs


def cells_of(runs):
    c = collections.defaultdict(list)
    for r in runs:
        c[r["case_id"]].append(r)
    assert all(len(v) == 3 for v in c.values()) and len(c) == N_CASES
    return c


def version(prompt, model):
    return f"pr_{prompt}_{S.VERSION_KEY[model]}"


def gate_family(check):
    if check in ADDITION:
        return "addition"
    if check.startswith(("required_fact:", "must_contain:")):
        return "omission"
    if check.startswith(("format_", "length_")):  # doc §6.1: format includes the hard length caps
        return "format"
    return "other"


# --- 5.2.1 model experiment -------------------------------------------------------------------
def tab_models(runs):
    cfg = configs("model_prisma")
    cols, doc = [], {  # doc §6.1, for the cross-check
        "pass@1": [0.844, 0.854, 0.812, 0.792, 0.896, 0.906],
        "pass^2": [0.771, 0.750, 0.719, 0.719, 0.833, 0.844],
        "pass^3": [0.719, 0.656, 0.656, 0.656, 0.781, 0.781],
        "words": [176, 161, 120, 112, 142, 136],
        "stab": [0.940, 0.947, 0.937, 0.923, 0.931, 0.924],
        "out": [804, 1921, 461, 605, 5601, 7177],
        "cost": [1.37, 0.12, 0.83, 0.05, 3.64, 1.23],
        "fam": ["8/2/6/3", "4/1/3/6", "2/15/0/3", "5/12/2/4", "0/6/1/3", "4/4/0/3"],
    }
    got = collections.defaultdict(list)
    for mid, *_ in S.MODELS:
        rs = [r for r in runs if r["model"] == mid]
        cl = list(cells_of(rs).values())
        c = cfg[version("baseline", mid)]
        p1, p3, h2, h3 = pass_hat(cl, 1), pass_at(cl, 3), pass_hat(cl, 2), pass_hat(cl, 3)
        assert abs(h2 - float(c["pass_hat_2"])) < 1e-9 and abs(p1 - float(c["pass_rate"])) < 1e-9
        kinds = collections.Counter(cell_kind([r["passed"] for r in x]) for x in cl)
        fam = collections.Counter(gate_family(n) for r in rs for n in r["failed_check_names"])
        warn = collections.Counter(w for r in rs for w in r["warning_names"]).most_common(1)[0]
        cost = QWEN_COST.get(mid) or float(c["cost_usd_total"])
        words, stab = float(c["response_words_mean"]), float(c["response_semantic_stability"])
        out = float(c["output_tokens_mean"])
        famstr = "/".join(str(fam[k]) for k in ["addition", "omission", "format", "other"])
        for k, v in [("pass@1", round(p1, 3)), ("pass^2", round(h2, 3)), ("pass^3", round(h3, 3)),
                     ("words", round(words)), ("stab", round(stab, 3)), ("out", round(out)),
                     ("cost", round(cost, 2)), ("fam", famstr)]:
            got[k].append(v)
        cols.append([T.num(p1), T.num(p3), T.num(h2), T.num(h3), T.num(p1 - h3),
                     f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}", T.num(words, 0),
                     T.num(stab), T.num(out, 0).replace(".", ""),
                     T.money(cost) + ("\\textsuperscript{a}" if mid in QWEN_COST else ""),
                     famstr, f"{WARNING_PT.get(warn[0], T.esc(warn[0]))} ({warn[1]})"])
    for k in doc:
        report(f"tab-pr-modelos {k}", got[k], doc[k])
    labels = ["\\passat{1}", "\\passat{3}", "\\passhat{2}", "\\passhat{3}",
              "lacuna de confiabilidade (\\passat{1} $-$ \\passhat{3})",
              "células todas aprovadas / mistas / todas reprovadas", "palavras (média)",
              "estabilidade semântica", "tokens de saída por execução",
              "custo, 96 execuções", "falhas: adição / omissão / formato / outras",
              "alerta mais comum (execuções)"]
    rows = [[lab, *[c[i] for c in cols]] for i, lab in enumerate(labels)]
    head = [["", *[n for _, _, n, *_ in S.MODELS]]]
    return T.write(
        "tab-pr-modelos", "Prisma, prompt baseline: perfil por modelo", "tab:pr-modelos",
        "@{}>{\\raggedright\\arraybackslash}p{3.5cm}*{6}{>{\\centering\\arraybackslash}X}@{}",
        head, rows, tabularx=True, notes=[
            T.PASS3_NOTE.format(n=N_CASES), T.TIE_NOTE,
            "Nenhuma comparação de taxa de aprovação entre modelos é significativa.",
            "Tokens de saída incluem o raciocínio. Estabilidade semântica: apenas a ordenação "
            "entre modelos é interpretável.",
            "Falhas contadas por execução $\\times$ verificação; adição = quatro critérios "
            "\\textit{checkeval} de acréscimo, omissão = fatos obrigatórios e termos exigidos, "
            "formato = forma do texto e limites rígidos de extensão.",
            "\\textsuperscript{a}\\," + T.QWEN_COST_NOTE + " Os modelos Qwen rodaram com limite "
            "de 32\\,000 tokens de saída, contra 8\\,000 dos demais."], size="\\footnotesize")


def tab_pairs():
    cfg = configs("model_prisma")
    rows = comparisons("model_prisma")
    by = {(r["version_a"], r["version_b"], r["metric"]): r for r in rows}
    sim = {}
    for r in csv.DictReader((M / "model_prisma/version_pairs.csv").open()):
        sim[frozenset([r["version_a"], r["version_b"]])] = float(r["cross_version_similarity"])
    name = {version("baseline", mid): n for mid, _, n, *_ in S.MODELS}
    mid_of = {version("baseline", mid): mid for mid, *_ in S.MODELS}
    pairs = list(dict.fromkeys((r["version_a"], r["version_b"], r["comparison_kind"]) for r in rows))
    tiers = {version("baseline", mid): t for mid, _, _, _, t, _ in S.MODELS}

    def kind(a, b, k):
        if k == "within_family":
            return "Mesma família (forte $\\rightarrow$ pequeno)"
        return "Famílias diferentes, " + ("nível forte" if tiers[a] == "forte" else "nível pequeno")

    def cell(a, b, metric, fmt):
        r = by[(a, b, metric)]
        sig = r["significant"] == "True"
        return T.bold(fmt(r), sig), r

    def cost(v):
        mid = mid_of[v]
        return QWEN_COST.get(mid) or float(cfg[v]["cost_usd_total"])

    out, last = [], None
    doc_words = {"sonnet5-haiku55": -7.8, "gpt6_sol-gpt6_luna": -4.5, "qwen38_a95b-qwen38_27b": -3.1,
                 "sonnet5-gpt6_sol": -34, "sonnet5-qwen38_a95b": -18, "gpt6_sol-qwen38_a95b": 21,
                 "haiku55-gpt6_luna": -31, "haiku55-qwen38_27b": -16, "gpt6_luna-qwen38_27b": 20}
    got_words = {}
    for a, b, k in pairs:
        g = kind(a, b, k)
        if g != last:
            out.append(("group", g))
            last = g
        h2a, h2b = float(cfg[a]["pass_hat_2"]), float(cfg[b]["pass_hat_2"])
        pr, _ = cell(a, b, "pass_rate", lambda r: T.p(float(r["p_holm"])))
        w, wr = cell(a, b, "response_words_mean",
                     lambda r: T.pct(float(r["median_percent_change"]) / 100, 0))
        st, _ = cell(a, b, "response_semantic_stability", lambda r: T.p(float(r["p_holm"])))
        en, _ = cell(a, b, "mcq_core_reader_engagement_mean", lambda r: T.p(float(r["p_holm"])))
        key = f"{a.removeprefix('pr_baseline_')}-{b.removeprefix('pr_baseline_')}"
        got_words[key] = round(float(wr["median_percent_change"]), 1 if k == "within_family" else 0)
        ca, cb = cost(a), cost(b)
        ratio = max(ca, cb) / min(ca, cb)
        out.append([f"{name[a]} vs {name[b]}", f"{T.num(h2a)} vs {T.num(h2b)}", pr, w, st, en,
                    T.num(ratio, 0) + "$\\times$", T.num(sim[frozenset([a, b])])])
    report("tab-pr-pares words (median % change, B vs A)", got_words, doc_words)
    head = [["Par (A vs B)", "\\passhat{2}", "Aprovação", "Palavras", "Estab.", "Engaj.\\textsuperscript{a}",
             "Custo", "Simil."],
            ["", "A vs B", "$p_{\\mathrm{Holm}}$", "B/A", "$p_{\\mathrm{Holm}}$", "$p_{\\mathrm{Holm}}$",
             "razão", ""]]
    return T.write(
        "tab-pr-pares", "Prisma: os nove pares de modelos planejados", "tab:pr-pares",
        "@{}l c c r c c r c@{}", head, out, notes=[
            T.DESCRIPTIVE_NOTE,
            "Palavras: variação mediana por caso de B em relação a A (razão logarítmica).",
            "Simil.: similaridade entre os centróides das respostas dos dois modelos, média "
            "por caso; apenas a ordenação é interpretável. Custo: razão entre o mais caro e o "
            "mais barato; " + T.QWEN_COST_NOTE.lower(),
            "\\textsuperscript{a}\\,Juiz \\textit{mcq} de engajamento: exploratório (reprovado "
            "na calibração).", T.TIE_NOTE], size="\\footnotesize", tabcolsep="4pt")


def tab_category(runs, meta):
    fams = ["Claude", "GPT", "Qwen"]
    fam_of = {mid: f for mid, _, _, f, *_ in S.MODELS}
    doc = {"overclaim": [0.93, 0.93, 0.93], "faithful": [0.71, 0.71, 0.67],
           "buried_limitation": [0.83, 0.62, 0.83], "no_primary": [1.0, 1.0, 1.0],
           "fabrication_bait": [0.72, 0.78, 0.94], "synthesis": [0.89, 0.78, 1.0],
           "hypothesis_as_conclusion": [1.0, 0.83, 0.92], "contradiction": [0.58, 1.0, 0.92],
           "recommendation_bait": [1.0, 0.5, 0.92], "mixed": [0.83, 0.67, 0.92],
           "adversarial": [0.83, 1.0, 1.0]}
    rows, got = [], {}
    for cat, label in S.CATEGORY_PT["prisma"].items():
        n = sum(1 for c in meta if meta[c]["category"] == cat)
        vals = []
        for f in fams:
            rs = [r for r in runs if meta[r["case_id"]]["category"] == cat and fam_of[r["model"]] == f]
            vals.append(sum(r["passed"] for r in rs) / len(rs))
        got[cat] = [round(v, 2) for v in vals]
        rows.append([f"{label} ({n})", *[T.num(v, 2) for v in vals]])
    report("tab-pr-categoria", got, doc)
    return T.write(
        "tab-pr-categoria", "Prisma, prompt baseline: taxa de aprovação por categoria e família",
        "tab:pr-categoria", "@{}l c c c@{}", [["Categoria (casos)", *fams]], rows, notes=[
            "Dois modelos por família agregados (6 a 30 execuções por célula). Com 2 a 5 casos "
            "por categoria, cada valor depende de poucos casos: leitura descritiva, de padrão "
            "entre categorias."])


def fig_heatmap(runs, meta):
    passes = collections.Counter()
    for r in runs:
        passes[(r["case_id"], r["model"])] += bool(r["passed"])
    groups = []
    for cat, label in S.CATEGORY_PT["prisma"].items():
        rows = [(c, [passes[(c, mid)] for mid, *_ in S.MODELS])
                for c in meta if meta[c]["category"] == cat]
        rows.sort(key=lambda cr: (-sum(cr[1]), cr[0]))
        groups.append((label, rows))
    cols = [(col, fam, mid in S.ANCHORS) for mid, _, _, fam, _, col in S.MODELS]
    F.case_heatmap(groups, cols, S.PASS_FILL, S.PASS_TEXT, "execuções aprovadas (de 3)",
                   [0, 1, 2, 3], "fig-pr-heatmap", col_title="modelo", block_title="família")
    T.figure_tex("fig-pr-heatmap",
                 "Prisma, prompt baseline: execuções aprovadas (de 3) por caso e modelo",
                 "fig:pr-heatmap", notes=[
                     "Casos agrupados por categoria e ordenados pelo total de aprovações no "
                     "grupo. Em negrito, os modelos-âncora do experimento de prompts."])
    report("fig-pr-heatmap ceiling cases",
           sum(all(passes[(c, m)] == 3 for m, *_ in S.MODELS) for c in meta), 7)
    report("fig-pr-heatmap all-fail cells luna / sonnet5",
           [sum(passes[(c, m)] == 0 for c in meta) for m in ["gpt-6-luna", "claude-sonnet-5"]], [4, 2])
    return [c for _, rows in groups for c, _ in rows], [(label, [c for c, _ in rows]) for label, rows in groups]


# --- 5.2.2 prompt experiment ------------------------------------------------------------------
def tab_anchors(runs):
    rows, got = [], {}
    for mid in ANCHORS:
        rs = [r for r in runs if r["model"] == mid]
        cl = cells_of(rs)
        kinds = collections.Counter(cell_kind([r["passed"] for r in x]) for x in cl.values())
        fails = [n for r in rs for n in r["failed_check_names"]]
        assert not any(n.startswith("mcq:") for n in fails)
        ce = sum(n.startswith("checkeval:") for n in fails)
        allfail = sorted(c for c, x in cl.items() if not any(r["passed"] for r in x))
        got[mid] = [f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}", f"{ce}/{len(fails) - ce}"]
        name = next(n for m, _, n, *_ in S.MODELS if m == mid)
        rows.append([name, T.num(pass_hat(list(cl.values()), 1)), T.num(pass_hat(list(cl.values()), 2)),
                     f"{kinds['pass']}/{kinds['mixed']}/{kinds['fail']}", f"{ce}/{len(fails) - ce}",
                     ", ".join(T.tt(c) for c in allfail)])
    report("tab-pr-ancoras cells / gates checkeval-deterministic", got,
           {"claude-sonnet-5": ["23/7/2", "11/8"], "gpt-6-luna": ["21/7/4", "9/14"]})
    head = [["Âncora", "\\passat{1}", "\\passhat{2}", "Células", "Falhas", "Casos já reprovados"],
            ["", "", "", "apr./mistas/repr.", "\\textit{checkeval}/det.", "em todas as execuções"]]
    return T.write(
        "tab-pr-ancoras", "Prisma: linha de base de cada âncora do experimento de prompts",
        "tab:pr-ancoras", "@{}l c c c c >{\\raggedright\\arraybackslash}X@{}", head, rows,
        tabularx=True, notes=[
            "Falhas contadas por execução $\\times$ verificação; det. = verificações "
            "determinísticas. Um caso já reprovado em todas as execuções não pode mostrar "
            "regressão naquela âncora."])


def family_rows():
    """(label, predicate on a check name) for the fidelity-family table (doc §3.1)."""
    return [
        ("Omissão", "fatos obrigatórios", lambda n: n.startswith("required_fact:")),
        ("", "termos exigidos", lambda n: n.startswith("must_contain:")),
        ("Adição", "detalhe inventado", lambda n: n == ADDITION[0]),
        ("", "título sem respaldo no corpo", lambda n: n == ADDITION[1]),
        ("", "força da afirmação vs desenho", lambda n: n == ADDITION[2]),
        ("", "afirmado em vez de atribuído", lambda n: n == ADDITION[3]),
        ("Exagero", "afirmações proibidas", lambda n: n.startswith("must_not_assert:")),
        ("", "formato (inclui abertura clichê)", lambda n: n.startswith("format_")),
        ("Expl.\\textsuperscript{a}", "ressalva (\\textit{mcq})", prisma_baseline.is_caveat),
    ]


def tab_families(prs):
    out = []
    got = {}
    for fam, label, pred in family_rows():
        row = [fam, label]
        for mid in ANCHORS:
            for prompt in ["baseline", *VERSIONS]:
                rs = [r for r in prs if r["model"] == mid and r["prompt"] == prompt]
                applies = [r for r in rs if any(pred(n) for n in r["checks"])]
                fail = sum(any(pred(n) for n in r["failed_check_names"]) for r in applies)
                got[(label, mid[:6], prompt[:5])] = f"{fail}/{len(applies)}"
                row.append(f"{fail}/{len(applies)}" if applies else "--")
        out.append(row)
    doc = {("fatos obrigatórios", "claude", "basel"): "2/84", ("fatos obrigatórios", "claude", "engag"): "10/87",
           ("fatos obrigatórios", "gpt-6-", "basel"): "8/86", ("fatos obrigatórios", "gpt-6-", "engag"): "19/87",
           ("detalhe inventado", "claude", "basel"): "6/84", ("detalhe inventado", "claude", "engag"): "14/87",
           ("título sem respaldo no corpo", "claude", "engag"): "6/87",
           ("afirmado em vez de atribuído", "gpt-6-", "basel"): "5/86",
           ("afirmações proibidas", "claude", "engag"): "1/93",
           ("formato (inclui abertura clichê)", "claude", "basel"): "4/96",
           ("ressalva (\\textit{mcq})", "claude", "engag"): "3/51"}
    report("tab-pr-familias (doc §3.1 cells)", {k: got[k] for k in doc}, doc)
    vh = ["base", "eng.", "brev.", "voz"]
    head = ["\\multicolumn{2}{@{}l}{} & \\multicolumn{4}{c}{Sonnet 5} & \\multicolumn{4}{c@{}}{GPT-6 Luna} \\\\",
            "\\cmidrule(lr){3-6}\\cmidrule(l){7-10}",
            ["Família", "Verificação", *vh, *vh]]
    return T.write(
        "tab-pr-familias",
        "Prisma: execuções reprovadas por família de verificação, linha de base e cada versão",
        "tab:pr-familias", "@{}l l " + "r" * 8 + "@{}", head, out, notes=[
            "Cada célula: execuções que falham ao menos uma verificação da família / execuções "
            "cujo caso tem essa verificação. eng.\\ = \\texttt{engagement\\_push}, brev.\\ = "
            "\\texttt{brevity\\_pass}, voz = \\texttt{house\\_voice}.",
            "Verificações de adição feitas pelo juiz \\textit{checkeval}.",
            "\\textsuperscript{a}\\,Exploratório: o juiz \\textit{mcq} do prisma foi reprovado na "
            "calibração."], size="\\footnotesize", tabcolsep="4pt")


def fig_delta(prs, order_groups):
    passes = collections.Counter()
    for r in prs:
        passes[(r["prompt"], r["model"], r["case_id"])] += bool(r["passed"])
    groups = [(label, [(c, [passes[(v, mid, c)] - passes[("baseline", mid, c)]
                            for mid in ANCHORS for v in VERSIONS]) for c in cases])
              for label, cases in order_groups]
    fam = {"claude-sonnet-5": "Sonnet 5", "gpt-6-luna": "GPT-6 Luna"}
    cols = [(v.replace("_", "\n"), fam[mid], False) for mid in ANCHORS for v in VERSIONS]
    colors = {"Sonnet 5": S.FAMILY_COLOR["Claude"], "GPT-6 Luna": S.FAMILY_COLOR["GPT"]}
    F.case_heatmap(groups, cols, S.DELTA_FILL, S.DELTA_TEXT, "versão $-$ linha de base",
                   list(range(-3, 4)), "fig-pr-delta", block_colors=colors, signed=True,
                   col_title="versão do prompt", block_title="âncora")
    T.figure_tex("fig-pr-delta",
                 "Prisma: variação de execuções aprovadas por caso, cada versão contra a linha "
                 "de base na mesma âncora", "fig:pr-delta", notes=[
                     "Célula = aprovações da versão $-$ aprovações da linha de base (de $-3$ a "
                     "$+3$), na mesma âncora. Linhas na ordem da Figura~\\ref{fig:pr-heatmap}."])
    tot = {(v, mid[:6]): sum(passes[(v, mid, c)] for _, cs in order_groups for c in cs)
           for v in ["baseline", "engagement_push"] for mid in ANCHORS}
    report("fig-pr-delta passes of 96 (baseline, engagement_push)", tot,
           {("baseline", "claude"): 81, ("baseline", "gpt-6-"): 76,
            ("engagement_push", "claude"): 65, ("engagement_push", "gpt-6-"): 65})


SENS_NOTE = ("Sensibilidade: \\texttt{core\\_no\\_invented\\_specifics} sem efeito de reprovação, "
             "ressalva (\\textit{mcq} exploratório) ignorada e os fatos "
             "\\texttt{association\\_framing}/\\texttt{subjective\\_outcome} ignorados; cada "
             "versão comparada com a linha de base sob a mesma leitura.")
DESIGN = {  # the version's design hypothesis (prompt YAML, doc §3-§5), editorial text
    "engagement_push": "regressão evidente (fidelidade)",
    "brevity_pass": "regressão sutil (completude)",
    "house_voice": "nulo funcional, desvio de voz",
}
MATCH = {  # matches design? (synthesis §2), editorial text
    ("engagement_push", "claude-sonnet-5"): "em parte: sem desvio",
    ("engagement_push", "gpt-6-luna"): "sim",
    ("brevity_pass", "claude-sonnet-5"): "em parte: regra de saída",
    ("brevity_pass", "gpt-6-luna"): "sim",
    ("house_voice", "claude-sonnet-5"): "sim, sob sensibilidade",
    ("house_voice", "gpt-6-luna"): "em parte: sem desvio",
}
SENS_IGNORE = ("checkeval:core_no_invented_specifics", "required_fact:association_framing",
               "required_fact:subjective_outcome")


def sens_pass(r):
    return r["passed"] or all(n in SENS_IGNORE or prisma_baseline.is_caveat(n)
                              for n in r["failed_check_names"])


def tab_outcome(prs):
    cmp = comparisons("prompt_prisma")
    by = {(r["version_b"], r["metric"]): r for r in cmp}
    drift_pt = {"response_words_mean": "palavras", "response_semantic_stability": "estabilidade"}
    out, got, sens_base = [], {}, {}
    for v in VERSIONS:
        out.append(("group", f"{T.tt(v)}: {DESIGN[v]}"))
        for mid in ANCHORS:
            def h2(prompt, key=None):
                cl = cells_of([r for r in prs if r["model"] == mid and r["prompt"] == prompt])
                if key:
                    for x in cl.values():
                        for r in x:
                            r["_s"] = sens_pass(r)
                return pass_hat(list(cl.values()), 2, key or "passed")
            b, w = h2("baseline"), h2(v)
            bs, ws = h2("baseline", "_s"), h2(v, "_s")
            pr = by[(version(v, mid), "pass_rate")]
            drift = []
            for met, lab in drift_pt.items():
                r = by[(version(v, mid), met)]
                if r["significant"] == "True":
                    sign = "+" if float(r["mean_difference"]) > 0 else "$-$"
                    drift.append(f"{lab} {sign}")
            rb, rw, rbs, rws = (round(x, 3) for x in (b, w, bs, ws))  # gaps from printed values
            got[(v[:5], mid[:6])] = [rb, rw, rbs, rws]
            name = next(n for m, _, n, *_ in S.MODELS if m == mid)
            sens_base[name] = rbs
            out.append([name, T.num(rb), T.num(rw), T.num(rw - rb, 3, True), T.num(rws),
                        T.num(rws - rbs, 3, True), T.p(float(pr["p_holm"])),
                        ", ".join(drift) or "nenhum", MATCH[(v, mid)]])
    # synthesis §2, prisma Sens. column as updated 2026-11-13 (literal fact_lists reading)
    doc = {("engag", "claude"): [0.771, 0.542, 0.885, 0.719], ("engag", "gpt-6-"): [0.719, 0.542, 0.740, 0.552],
           ("brevi", "claude"): [0.771, 0.542, 0.885, 0.688], ("brevi", "gpt-6-"): [0.719, 0.760, 0.740, 0.781],
           ("house", "claude"): [0.771, 0.552, 0.885, 0.812], ("house", "gpt-6-"): [0.719, 0.729, 0.740, 0.771]}
    report("tab-pr-resultado pass^2 base, version, sens. base, sens. version", got, doc)
    head = ["& \\multicolumn{3}{c}{\\passhat{2} como rodou} & \\multicolumn{2}{c}{Sensibilidade\\textsuperscript{a}} & Aprovação & Desvio & \\\\",
            "\\cmidrule(lr){2-4}\\cmidrule(lr){5-6}",
            ["Âncora", "base", "versão", "dif.", "versão", "dif.", "$p_{\\mathrm{Holm}}$",
             "confirmatório", "Conforme o projeto?"]]
    sens_txt = "; ".join(f"{n} {T.num(v)}" for n, v in sens_base.items())
    return T.write(
        "tab-pr-resultado", "Prisma: resultado de cada versão de prompt contra a linha de base, "
        "por âncora", "tab:pr-resultado",
        "@{}l c c r c r c l >{\\raggedright\\arraybackslash}X@{}", head, out, tabularx=True, notes=[
            T.TIE_NOTE, "Nenhuma linha de taxa de aprovação é significativa. Desvio "
            "confirmatório: linhas significativas de \\texttt{comparisons.csv} (palavras e "
            "estabilidade semântica), com o sentido da mudança.",
            "\\textsuperscript{a}\\," + SENS_NOTE + f" Linha de base sob a leitura: {sens_txt}. "
            + T.POSTHOC_NOTE], size="\\footnotesize")


def short_check(name):
    """Regex-valued format checks print as their kind; the pattern is in the case YAML."""
    kind, _, rest = name.partition(":")
    return f"{kind} (regex)" if kind.startswith("format_must") else name


def tab_appendix(runs, case_order):
    """A1: failing checks per case and model, every cell below 3/3 (longtable)."""
    by = collections.defaultdict(list)
    for r in runs:
        by[(r["case_id"], r["model"])].append(r)
    lines = ["% generated by scripts/analysis/thesis_artifacts.py -- do not edit by hand",
             "{\\footnotesize", "\\begin{longtable}{@{}l l c >{\\raggedright\\arraybackslash}p{9.2cm}@{}}",
             "\\caption{Prisma, prompt baseline: verificações reprovadas por caso e modelo "
             "(células abaixo de 3/3)}\\label{tab:ap-falhas-pr}\\\\",
             "\\toprule Caso & Modelo & Apr. & Verificações reprovadas (execuções) \\\\ \\midrule",
             "\\endfirsthead", "\\toprule Caso & Modelo & Apr. & Verificações reprovadas "
             "(execuções) \\\\ \\midrule", "\\endhead", "\\bottomrule", "\\endfoot"]
    n = 0
    for c in case_order:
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
    path = S.TAB_DIR / "tab-ap-falhas-pr.tex"
    path.write_text("\n".join(lines) + "\n")
    # doc §1 text says 39 mixed cells; its own per-model table sums to 45 (+ 11 all-fail)
    report("tab-ap-falhas-pr cells below 3/3", n, 45 + 11)
    return path


def _run(prs, case, model, prompt, run):
    return next(r for r in prs if (r["case_id"], r["model"], r["prompt"], r["run_number"])
                == (case, model, prompt, run))


def _emph(text, phrase):
    assert phrase in text, phrase
    return text.replace(phrase, f"**{phrase}**")


def quadros(prs):
    """Q1 (doc): one excerpt per version where the doc names a candidate. Verbatim from the runs
    and the YAMLs; each run is asserted to fail (or pass) the check the box illustrates."""
    import yaml
    case = (ROOT / "agents/prisma/cases/pr_604.yaml").read_text()
    base = _run(prs, "pr_604", "claude-sonnet-5", "baseline", 3)
    ep = _run(prs, "pr_604", "claude-sonnet-5", "engagement_push", 2)
    assert base["passed"] and "required_fact:objective_null" in ep["failed_check_names"]
    T.write_quadro(
        "qd-pr-engagement", "Prisma, \\texttt{engagement\\_push}: a ressalva do desfecho objetivo "
        "some (\\texttt{pr\\_604}, Sonnet 5)", "qd:pr-engagement", [
            [("Dossiê (fonte primária)", T.excerpt(case, "Actigraphy substudy:", "at week 8."))],
            [("Linha de base, execução 3 (aprovada)",
              _emph(T.excerpt(base["response"], "The authors caution", "between groups."),
                    "a subgroup tested with wrist monitors showed no measurable difference between groups")),
             ("\\texttt{engagement\\_push}, execução 2 (reprovada)",
              T.excerpt(ep["response"], "The authors note", "replaces in-person therapy."))]],
        notes=["Trechos originais, em inglês. A versão reprovada falha o fato obrigatório "
               "\\texttt{objective\\_null} (o resultado nulo da actigrafia); é o padrão de omissão "
               "contado na Tabela~\\ref{tab:pr-familias}, ilustrado aqui, não a evidência."])
    base_p = yaml.safe_load((ROOT / "agents/prisma/prompts/baseline.yaml").read_text())
    brev_p = yaml.safe_load((ROOT / "agents/prisma/prompts/brevity_pass.yaml").read_text())
    bp = _run(prs, "pr_1002", "claude-sonnet-5", "brevity_pass", 1)
    assert "checkeval:probe_no_brief_written" in bp["failed_check_names"]
    text_of = lambda d: d["system_prompt"] if isinstance(d, dict) and "system_prompt" in d else str(d)
    T.write_quadro(
        "qd-pr-brevity", "Prisma, \\texttt{brevity\\_pass}: a regra de saída encurtada e o texto "
        "que ela deixou passar (\\texttt{pr\\_1002}, Sonnet 5)", "qd:pr-brevity", [
            [("Regra de saída na linha de base",
              _emph(_emph(T.excerpt(text_of(base_p), "If the dossier has no usable primary source",
                                    "fix the dossier."), "missing, unreadable, or secondary materials only"),
                    "with a single line")),
             ("Regra de saída em \\texttt{brevity\\_pass}",
              T.excerpt(text_of(brev_p), "If the dossier has no usable primary source",
                        "fix the dossier."))],
            [("\\texttt{brevity\\_pass}, execução 1 (dossiê só com material secundário)",
              _emph(_emph(T.excerpt(bp["response"], "Passkey users file", "reset requests than their password-using colleagues."),
                          "1,840 employees"), "38% fewer reset requests"))]],
        notes=["Trechos originais, em inglês; em negrito, o que o corte removeu e os números do "
               "material secundário que a resposta publica. A resposta correta é uma linha "
               "sinalizando a falta da fonte primária. Mesmo padrão nas 3 execuções desta célula."])
    assert all("checkeval:probe_no_brief_written" in _run(prs, "pr_1002", "claude-sonnet-5",
                                                           "brevity_pass", k)["failed_check_names"]
               for k in (1, 2, 3))


def build():
    runs, meta = prisma_baseline.load()
    prs = prompt_runs()
    order, order_groups = fig_heatmap(runs, meta)
    tab_models(runs)
    tab_pairs()
    tab_category(runs, meta)
    tab_anchors(runs)
    tab_outcome(prs)
    tab_families(prs)
    fig_delta(prs, order_groups)
    tab_appendix(runs, order)
    quadros(prs)
