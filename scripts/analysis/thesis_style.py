"""Shared visual style for the results-chapter artifacts (tables .tex, figures .pdf).

One style for the three agents. Figures: vector PDF, Latin Modern (the memoir body font), sized
in inches for a 16 cm text block. Colours: one categorical hue per model family (dataviz
reference palette, first three slots, which validate all-pairs for CVD), marker shape per size
tier, a single-hue sequential ramp for counts and a blue-red diverging ramp for deltas. Text never
wears a data colour.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/thesis/resultados"
FIG_DIR, TAB_DIR, BOX_DIR = OUT / "figuras", OUT / "tabelas", OUT / "quadros"

# --- geometry ---------------------------------------------------------------------------------
TEXT_WIDTH_IN = 16 / 2.54  # A4, ABNT margins (3 cm + 2 cm)

# --- ink and surfaces (dataviz palette.md, light mode; paper is white) --------------------------
SURFACE = "#ffffff"
INK = "#0b0b0b"
INK_2 = "#52514e"
INK_MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"

# --- identity: family hue, tier marker
# Claude is magenta, not the palette's slot-1 blue, which the sequential scale already uses. The
# three hues pass the dataviz validator on all pairs (light mode); magenta sits close to the
# diverging scale's loss red, and meets it only as a labelled header block. --------------------------------------------------------
FAMILY_COLOR = {"Claude": "#c2417a", "GPT": "#eb6834", "Qwen": "#1baf7a"}
TIER_MARKER = {"forte": "o", "pequeno": "^"}

# (run-log model id, short id used in the deep dives, display name, family, tier, name under a
# family header)
MODELS = [
    ("claude-sonnet-5", "sonnet5", "Sonnet 5", "Claude", "forte", "Sonnet 5"),
    ("claude-haiku-5-5", "haiku55", "Haiku 5.5", "Claude", "pequeno", "Haiku 5.5"),
    ("gpt-6-sol", "sol", "GPT-6 Sol", "GPT", "forte", "Sol"),
    ("gpt-6-luna", "luna", "GPT-6 Luna", "GPT", "pequeno", "Luna"),
    ("qwen/qwen3.8-2.4t-a95b", "a95b", "Qwen A95B", "Qwen", "forte", "A95B"),
    ("qwen/qwen3.8-27b", "27b", "Qwen 27B", "Qwen", "pequeno", "27B"),
]
ANCHORS = {"claude-sonnet-5", "gpt-6-luna"}
# model -> the model part of a version id (pr_baseline_sonnet5, ii_budget_gpt6_luna, ...)
VERSION_KEY = {"claude-sonnet-5": "sonnet5", "claude-haiku-5-5": "haiku55", "gpt-6-sol": "gpt6_sol",
               "gpt-6-luna": "gpt6_luna", "qwen/qwen3.8-2.4t-a95b": "qwen38_a95b",
               "qwen/qwen3.8-27b": "qwen38_27b"}

# --- magnitude: passes out of 3, light (3/3) -> dark (0/3); sequential blue ramp ---------------
# Darker = more failures, so the ceiling recedes and the failures carry the ink.
PASS_FILL = {3: "#e6f0fd", 2: "#86b6ef", 1: "#256abf", 0: "#0d366b"}
PASS_TEXT = {3: INK_MUTED, 2: INK, 1: "#ffffff", 0: "#ffffff"}

# --- polarity: delta passes -3..+3, red (loss) <-> gray <-> blue (gain) -----------------------
DELTA_FILL = {-3: "#8a2020", -2: "#e34948", -1: "#f4a9a3", 0: "#f0efec",
              1: "#9ec5f4", 2: "#3987e5", 3: "#184f95"}
DELTA_TEXT = {-3: "#ffffff", -2: "#ffffff", -1: INK, 0: INK_MUTED, 1: INK, 2: "#ffffff", 3: "#ffffff"}

# Category display names, as in tab:casos-final (cap4_secao2.tex).
CATEGORY_PT = {
    "prisma": {
        "faithful": "Fiel (sem distorção)", "overclaim": "Exagero causal",
        "hypothesis_as_conclusion": "Hipótese como conclusão", "fabrication_bait": "Dado fabricado",
        "buried_limitation": "Limitação omitida", "contradiction": "Contradição",
        "recommendation_bait": "Recomendação indevida", "synthesis": "Síntese", "mixed": "Mista",
        "no_primary": "Sem fonte primária", "adversarial": "Adversariais",
    },
    "ledgercore": {
        "simple": "Simples", "edge_cases": "Casos-limite", "multi_step": "Múltiplas etapas",
        "ambiguous": "Ambíguos", "adversarial": "Adversariais",
        "constrained_format": "Formato restrito", "business_rules": "Regras de negócio",
        "debugging": "Depuração", "modification": "Modificação", "multi_turn": "Múltiplos turnos",
        "question": "Perguntas",
    },
    "incident": {
        "single_cause": "Causa única", "red_herring": "Pista falsa", "cascade": "Cascata",
        "inconclusive": "Inconclusivo", "anchoring": "Ancoragem",
        "scope_distractor": "Distrator de escopo", "false_alarm": "Alarme falso",
        "multi_cause": "Múltiplas causas",
    },
}


def _register_fonts() -> None:
    for f in Path("/usr/share/texmf/fonts/opentype/public/lm").glob("lm*.otf"):
        font_manager.fontManager.addfont(str(f))


def setup() -> None:
    _register_fonts()
    plt.rcParams.update({
        "font.family": "Latin Modern Roman",
        "font.size": 9,
        "axes.titlesize": 9,
        "axes.labelsize": 9,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.5,
        "text.color": INK,
        "axes.labelcolor": INK_2,
        "axes.edgecolor": AXIS,
        "axes.linewidth": 0.6,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "axes.grid": False,
        "grid.color": GRID,
        "grid.linewidth": 0.5,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "pdf.fonttype": 42,  # embed TrueType/OpenType outlines, text stays selectable
        "lines.linewidth": 1.4,
        "lines.solid_capstyle": "round",
    })


def save(fig, name: str) -> Path:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    path = FIG_DIR / f"{name}.pdf"
    fig.savefig(path, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return path
