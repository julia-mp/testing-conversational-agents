"""Judge-calibration artifacts for Section 4.3 (validation half, thinking level `low`).

Run: uv run python scripts/analysis/thesis_calibration.py
Writes docs/thesis/resultados/tabelas/tab-calib-{validacao,situacao}.tex and
docs/thesis/resultados/figuras/fig-calib-loo.{pdf,tex}. Numbers are recomputed from the stored
annotations and verdicts with the same functions as scripts/calibration/calibration_agreement.py,
never retyped from docs/judge_calibration.md (section 7c). No API calls.

Bootstrap CIs resample outputs (item ids) with replacement, 2000 draws, seed 20261107, as in the
docs; draws where the statistic is undefined (no variation in the labels) are left out.
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "scripts" / "calibration", ROOT / "scripts" / "analysis"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import calibration_agreement as CA  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import thesis_style as S  # noqa: E402
from core.loaders import load_judge_catalog  # noqa: E402
from metrics.agreement import judge_vs_consensus  # noqa: E402

SPLIT, SETTING = "validation", "low"
DRAWS, SEED = 2000, 20261107

# (agent dir, judge type, display name), in the order of the table
JUDGES = [
    ("incident_investigator", "checkeval", "Investigador", "CheckEval"),
    ("incident_investigator", "mcq", "Investigador", "MCQ"),
    ("prisma", "checkeval", "Prisma", "CheckEval"),
    ("prisma", "mcq", "Prisma", "MCQ"),
    ("ledgercore", "checkeval", "LedgerCore", "CheckEval"),
    ("ledgercore", "mcq", "LedgerCore", "MCQ"),
]
TRUSTED_COLOR, REJECTED_COLOR = "#256abf", "#e34948"


def load(agent: str, judge_type: str):
    catalog = load_judge_catalog(agent)
    rows = CA.load_jsonl(CA.EXPORT_DIR / agent / "annotations.jsonl")
    rows = CA.in_split(rows, CA.load_key(agent), SPLIT)
    human = CA.human_ratings(rows, judge_type, catalog)
    judge = CA.judge_labels(CA.verdict_path(CA.AGENTS[agent], SETTING, SPLIT), judge_type, agent)
    return human, judge


def bootstrap_ci(human, judge, judge_type: str) -> tuple[float, float]:
    if judge_type == "checkeval":
        human, _ = CA.complete_units(human, CA.N_RATERS)
    items = sorted({unit[0] for unit in human})
    by_item: dict = {}
    for unit, ratings in human.items():
        by_item.setdefault(unit[0], []).append((unit, ratings))
    rng = random.Random(SEED)
    values = []
    for _ in range(DRAWS):
        h, j = {}, {}
        for i, item in enumerate(rng.choices(items, k=len(items))):
            for unit, ratings in by_item[item]:
                key = ((unit[0], i), unit[1])  # criterion stays at index 1 (by_criterion)
                h[key], j[key] = ratings, judge[unit]
        pairs, _ = judge_vs_consensus(h, j)
        value = CA.statistic(pairs, judge_type) if pairs else math.nan
        if not math.isnan(value):
            values.append(value)
    if not values:
        return math.nan, math.nan
    values.sort()
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def loo_summary(loo: dict) -> dict | None:
    scored = {a: d for a, d in loo.items() if not (math.isnan(d["annotator"]) or math.isnan(d["judge"]))}
    if not scored:
        return None
    n = len(scored)
    return {
        "annotator": sum(d["annotator"] for d in scored.values()) / n,
        "judge": sum(d["judge"] for d in scored.values()) / n,
        "beats": sum(d["judge"] >= d["annotator"] for d in scored.values()),
        "n": n,
        "points": [d["annotator"] for d in scored.values()],
    }


def num(x: float, digits: int = 3) -> str:
    if math.isnan(x):
        return "--"
    return f"{x:.{digits}f}".replace(".", "{,}").replace("-", "$-$")


def main() -> None:
    S.setup()
    results = []
    for agent, judge_type, agent_pt, type_pt in JUDGES:
        human, judge = load(agent, judge_type)
        r = CA.judge_agreement(human, judge, judge_type)
        loo = loo_summary(r["loo"])
        lo, hi = bootstrap_ci(human, judge, judge_type)
        if loo is None or math.isnan(r["judge_human"]):
            outcome = "não avaliável"
        elif r["judge_human"] > 0 and loo["judge"] >= loo["annotator"]:
            outcome = "confiável"
        else:
            outcome = "exploratório"
        if agent == "prisma" and judge_type == "mcq":
            outcome = "exploratório"  # decided 2026-11-03, whatever validation shows
        results.append({"agent": agent_pt, "type": type_pt, "jt": judge_type, "r": r, "loo": loo,
                        "ci": (lo, hi), "outcome": outcome})
        print(f"{agent_pt:<12} {type_pt:<9} h-h {r['human_human']:.3f} j-h {r['judge_human']:.3f} "
              f"CI [{lo:.2f}, {hi:.2f}] {outcome}")
    write_table(results)
    write_figure(results)


def write_table(results: list[dict]) -> None:
    """Two tables: the agreement numbers (descriptive), then the acceptance verdict."""
    write_agreement_table(results)
    write_verdict_table(results)


def write_agreement_table(results: list[dict]) -> None:
    lines = []
    for x in results:
        r, (lo, hi) = x["r"], x["ci"]
        stat = r"$\kappa$" if x["jt"] == "checkeval" else r"$\alpha$"
        ci = "--" if math.isnan(lo) else f"[{num(lo, 2)}; {num(hi, 2)}]"
        lines.append(
            f"    {x['agent']} & {x['type']} & {stat} & {r['n_units']} & {num(r['judge_human'])} & "
            f"{ci} & {num(r['human_human'])} \\\\"
        )
    body = "\n".join(lines)
    tex = rf"""% generated by scripts/analysis/thesis_calibration.py -- do not edit by hand
\begin{{table}}[H]
  \centering
  \caption{{Concordância dos juízes com o consenso humano na metade de validação (nível de raciocínio \texttt{{low}})}}
  \label{{tab:calib-validacao}}
  \footnotesize
  \begin{{tabular}}{{llcrrcr}}
    \toprule
    Agente & Juiz & Estat. & Unid. & Juiz--cons. & IC 95\% & Hum.--hum. \\
    \midrule
{body}
    \bottomrule
  \end{{tabular}}
  \floatfoot{{Nota: Unid. = pares (saída, critério). Juiz--cons. = concordância do juiz com o consenso dos cinco anotadores (maioria ou mediana). IC 95\% por \textit{{bootstrap}} sobre as saídas (2000 reamostragens), apenas descritivo. Hum.--hum. = concordância entre os cinco anotadores, mostrada como medida da dificuldade de cada conjunto; não é comparável a Juiz--cons., porque o consenso já atenua o ruído individual. Fonte: Autor}}
\end{{table}}
"""
    S.TAB_DIR.mkdir(parents=True, exist_ok=True)
    (S.TAB_DIR / "tab-calib-validacao.tex").write_text(tex, encoding="utf-8")


def write_verdict_table(results: list[dict]) -> None:
    lines = []
    for x in results:
        r, loo = x["r"], x["loo"]
        a = r"$\checkmark$" if r["judge_human"] > 0 else ("--" if math.isnan(r["judge_human"]) else r"$\times$")
        if loo is None:
            loo_cells, b = "-- & -- & --", "--"
        else:
            loo_cells = f"{num(loo['judge'])} & {num(loo['annotator'])} & {loo['beats']}/{loo['n']}"
            b = r"$\checkmark$" if loo["judge"] >= loo["annotator"] else r"$\times$"
        outcome = x["outcome"] + (r"\textsuperscript{*}" if x["agent"] == "Prisma" and x["jt"] == "mcq" else "")
        lines.append(f"    {x['agent']} & {x['type']} & {a} & {loo_cells} & {b} & {outcome} \\\\")
    body = "\n".join(lines)
    tex = rf"""% generated by scripts/analysis/thesis_calibration.py -- do not edit by hand
\begin{{table}}[H]
  \centering
  \caption{{Aplicação da regra de aceitação aos juízes na metade de validação}}
  \label{{tab:calib-situacao}}
  \footnotesize
  \begin{{tabular}}{{llcrrccl}}
    \toprule
    & & & \multicolumn{{3}}{{c}}{{\textit{{Leave-one-out}}}} & & \\
    \cmidrule(lr){{4-6}}
    Agente & Juiz & (a) & Juiz & Anot. & Iguala/supera & (b) & Situação \\
    \midrule
{body}
    \bottomrule
  \end{{tabular}}
  \floatfoot{{Nota: (a) concordância do juiz com o consenso maior que zero (Tabela~\ref{{tab:calib-validacao}}). \textit{{Leave-one-out}}: média da concordância do juiz e dos anotadores com o consenso dos demais anotadores (Figura~\ref{{fig:calib-loo}}); Iguala/supera = número de anotadores que o juiz iguala ou supera. (b) a média do juiz é maior ou igual à dos anotadores. O CheckEval do LedgerCore não é avaliável porque o consenso humano e o juiz responderam ``sim'' em todas as unidades, o que deixa o kappa de Fleiss indefinido. \textsuperscript{{*}}Exploratório por decisão anterior à validação, independentemente do resultado. Fonte: Autor}}
\end{{table}}
"""
    (S.TAB_DIR / "tab-calib-situacao.tex").write_text(tex, encoding="utf-8")


def write_figure(results: list[dict]) -> None:
    rows = [x for x in results if x["loo"] is not None]
    fig, ax = plt.subplots(figsize=(0.9 * S.TEXT_WIDTH_IN, 0.42 * len(rows) + 0.7))
    for y, x in enumerate(reversed(rows)):
        loo = x["loo"]
        trusted = x["outcome"] == "confiável"
        color = TRUSTED_COLOR if trusted else REJECTED_COLOR
        ax.scatter(loo["points"], [y] * len(loo["points"]), s=12, color=S.INK_MUTED, alpha=0.45,
                   linewidths=0, zorder=2)
        ax.plot([loo["annotator"], loo["judge"]], [y, y], color=S.AXIS, lw=1.2, zorder=1)
        ax.scatter([loo["annotator"]], [y], marker="D", s=30, color=S.INK_2, zorder=3)
        ax.scatter([loo["judge"]], [y], marker="o", s=42, color=color, zorder=4)
    ax.axvline(0, color=S.AXIS, lw=0.6, ls="--", zorder=0)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{x['agent']} — {x['type']}" for x in reversed(rows)])
    ax.set_xlabel("Concordância com o consenso dos outros quatro anotadores ($\\kappa$ ou $\\alpha$)")
    ax.grid(axis="x")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    handles = [
        plt.Line2D([], [], ls="", marker="o", ms=4, color=S.INK_MUTED, alpha=0.6, label="Anotador individual"),
        plt.Line2D([], [], ls="", marker="D", ms=5, color=S.INK_2, label="Média dos anotadores"),
        plt.Line2D([], [], ls="", marker="o", ms=6, color=TRUSTED_COLOR, label="Juiz (confiável)"),
        plt.Line2D([], [], ls="", marker="o", ms=6, color=REJECTED_COLOR, label="Juiz (exploratório)"),
    ]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.4, -0.24), ncol=4, frameon=False,
              handletextpad=0.3, columnspacing=1.2)
    S.save(fig, "fig-calib-loo")
    tex = r"""% generated by scripts/analysis/thesis_calibration.py -- do not edit by hand
\begin{figure}[H]
  \centering
  \includegraphics{resultados/figuras/fig-calib-loo.pdf}
  \caption{Validação cruzada \textit{leave-one-out} na metade de validação: o juiz e cada anotador comparados com o consenso dos demais anotadores}
  \label{fig:calib-loo}
  \floatfoot{Nota: Cada anotador é deixado de fora uma vez, e o consenso dos outros quatro serve de referência. O anotador deixado de fora e o juiz são comparados com essa referência nas mesmas unidades. Cada anotador aparece com a concordância obtida contra o consenso dos demais. O valor do juiz é a média das suas cinco comparações, uma para cada referência. O CheckEval do LedgerCore não aparece porque, na metade de validação, o consenso humano e o juiz responderam ``sim'' em todas as unidades, o que deixa o kappa de Fleiss indefinido. Fonte: Autor}
\end{figure}
"""
    (S.FIG_DIR / "fig-calib-loo.tex").write_text(tex, encoding="utf-8")


if __name__ == "__main__":
    main()
