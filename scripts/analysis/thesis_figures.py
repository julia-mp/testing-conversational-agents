"""Figure builders shared by the three agents (one function per figure form)."""

from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

import thesis_style as S

GAP_IN = 0.022  # white gap between touching cells (the dataviz "surface gap", ~2 px)


def _label(v, signed):
    if not signed or v == 0:
        return str(v)
    return f"+{v}" if v > 0 else f"\u2212{-v}"


def case_heatmap(groups, columns, fill, text, legend_title, legend_levels, name,
                 row_h=0.165, col_w=0.6, label_w=1.45, case_w=0.55, group_gap=0.5,
                 block_colors=None, signed=False, col_title=None, block_title=None, rotate=False, mono=False):
    """Case x column heatmap with the value printed in every cell.

    groups: [(group label, [(case id, [value per column]), ...]), ...] in display order.
    columns: [(display name, family, is_anchor)]; consecutive columns of one family share a
    header block. fill/text: value -> colour. block_colors: header-block label -> colour
    (default: the family hue). signed: print +1 / -1. col_title: label at the left of the
    column-name row (what the columns are); block_title: the same for the header blocks. rotate: column names vertical, for long names.
    mono: column names in the monospace face (identifiers). Units: x in columns, y in rows.
    """
    n_rows = sum(len(rows) for _, rows in groups)
    height = n_rows + group_gap * (len(groups) - 1)
    # column-name row height, in rows: one line, or the longest name standing vertical
    lines = max(c[0].count("\n") + 1 for c in columns)
    name_h = (max(len(c[0]) for c in columns) * 0.6 * 7.5 / 72 / row_h + 0.4) if rotate else \
        0.2 + 0.85 * lines
    top, bottom = 1.4 + name_h, height + 2.3
    x0 = (label_w + case_w) / col_w
    width = x0 + len(columns) + 0.15
    fig = plt.figure(figsize=(width * col_w, (bottom + top) * row_h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(bottom, -top)
    ax.axis("off")
    gx, gy = GAP_IN / col_w, GAP_IN / row_h

    def cell(x, y, v):
        ax.add_patch(Rectangle((x + gx / 2, y + gy / 2), 1 - gx, 1 - gy,
                               facecolor=fill[v], edgecolor="none"))
        ax.text(x + 0.5, y + 0.52, _label(v, signed), ha="center", va="center", fontsize=7.5, color=text[v])

    y = 0.0
    for gi, (glabel, rows) in enumerate(groups):
        y += group_gap if gi else 0
        y_top = y
        for case, values in rows:
            ax.text(x0 - 0.1, y + 0.52, case, ha="right", va="center", fontsize=7.5,
                    family="Latin Modern Mono", color=S.INK_2)
            for j, v in enumerate(values):
                cell(x0 + j, y, v)
            y += 1
        ax.text(0.0, y_top + 0.52, glabel, ha="left", va="center", fontsize=8, color=S.INK)

    # header: family block, then model names (anchors in bold)
    fams = []
    for j, (_, fam, _) in enumerate(columns):
        if fams and fams[-1][0] == fam:
            fams[-1][2] = j
        else:
            fams.append([fam, j, j])
    for fam, a, b in fams:  # family block: the label sits inside its family's fill
        ax.add_patch(Rectangle((x0 + a + gx / 2, -name_h - 1.3), b - a + 1 - gx, 1.1,
                               facecolor=(block_colors or S.FAMILY_COLOR)[fam], edgecolor="none"))
        ax.text(x0 + (a + b + 1) / 2, -name_h - 0.73, fam, ha="center", va="center", fontsize=8,
                color="#ffffff")
    for j, (cname, _, anchor) in enumerate(columns):
        ax.text(x0 + j + 0.5, -0.2, cname, ha="center", va="bottom", fontsize=7.5, color=S.INK,
                weight="bold" if anchor else "normal", rotation=90 if rotate else 0, linespacing=1.0,
                family="Latin Modern Mono" if mono else None)
    if block_title:
        ax.text(x0 - 0.1, -name_h - 0.73, block_title, ha="right", va="center", fontsize=7.5,
                color=S.INK_2, style="italic")
    if col_title:
        ax.text(x0 - 0.1, -0.2 - 0.85 * lines / 2, col_title, ha="right", va="center", fontsize=7.5,
                color=S.INK_2, style="italic")
        if anchor:
            ax.text(x0 + j + 0.5, height + 0.2, "âncora", ha="center", va="top", fontsize=7,
                    color=S.INK_2, style="italic")

    # legend: discrete swatches below the grid
    ly = height + 1.25
    ax.text(x0 - 0.1, ly + 0.52, legend_title, ha="right", va="center", fontsize=7.5,
            color=S.INK_2)
    step = min(1.0, len(columns) / len(legend_levels))  # the legend never outgrows the grid
    for i, v in enumerate(legend_levels):
        ax.add_patch(Rectangle((x0 + i * step + gx / 2, ly + gy / 2), step - gx, 1 - gy,
                               facecolor=fill[v], edgecolor="none"))
        ax.text(x0 + (i + 0.5) * step, ly + 0.52, _label(v, signed), ha="center", va="center",
                fontsize=7.5, color=text[v])
    return S.save(fig, name)
