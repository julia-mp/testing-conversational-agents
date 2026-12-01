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
                 block_colors=None, signed=False, col_title=None, block_title=None, rotate=False, mono=False,
                 hide=None, quiet_blocks=False, sections=None):
    """Case x column heatmap with the value printed in every cell but the hidden one.

    groups: [(group label, [(case id, [value per column]), ...]), ...] in display order.
    columns: [(display name, family, is_anchor)]; consecutive columns of one family share a
    header block. fill/text: value -> colour. block_colors: header-block label -> colour
    (default: the family hue). signed: print +1 / -1. col_title: label at the left of the
    column-name row (what the columns are); block_title: the same for the header blocks. rotate: column names vertical, for long names.
    mono: column names in the monospace face (identifiers). hide: a value whose cells keep their
    fill but print no number (the uninformative majority, e.g. 3 of 3 passes or a delta of 0), so
    the eye lands on the rest; the legend still prints it. quiet_blocks: header blocks as ink text
    over a thin family-hue rule, so the header does not outweigh the data. sections: {group index:
    title}, a heading (with extra space) above that group, for a grouping above the groups.
    Units: x in columns, y in rows.
    """
    sections = sections or {}
    sec_h = 1.5  # rows taken by a section heading
    n_rows = sum(len(rows) for _, rows in groups)
    height = n_rows + group_gap * (len(groups) - 1) + sec_h * len(sections)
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
        if v != hide:
            ax.text(x + 0.5, y + 0.52, _label(v, signed), ha="center", va="center", fontsize=7.5,
                    color=text[v])

    y = 0.0
    for gi, (glabel, rows) in enumerate(groups):
        y += group_gap if gi else 0
        if gi in sections:
            y += sec_h
            ax.text(0.0, y - 0.55, sections[gi], ha="left", va="center", fontsize=8, style="italic",
                    color=S.INK_2)
            ax.plot([0.0, x0 + len(columns)], [y - 0.05, y - 0.05], color=S.AXIS, lw=0.6)
        y_top = y
        for case, values in rows:
            ax.text(x0 - 0.1, y + 0.52, case, ha="right", va="center", fontsize=7.5,
                    family=None if " " in case else "Latin Modern Mono", color=S.INK_2)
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
        hue = (block_colors or S.FAMILY_COLOR)[fam]
        if quiet_blocks:  # ink label over a thin rule in the family hue
            ax.add_patch(Rectangle((x0 + a + gx / 2, -name_h - 0.35), b - a + 1 - gx, 0.22,
                                   facecolor=hue, edgecolor="none"))
        else:
            ax.add_patch(Rectangle((x0 + a + gx / 2, -name_h - 1.3), b - a + 1 - gx, 1.1,
                                   facecolor=hue, edgecolor="none"))
        ax.text(x0 + (a + b + 1) / 2, -name_h - 0.73, fam, ha="center", va="center", fontsize=8,
                color=S.INK if quiet_blocks else "#ffffff")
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
            ax.text(x0 + j + 0.5, height + 0.2, "referência", ha="center", va="top", fontsize=7,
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


# --- forms added for the model experiment (shared by the three agents) ------------------------

def _num_pt(x, d):
    return f"{x:.{d}f}".replace(".", ",").replace("-", "−")


def pair_panels(groups, name, tie=(0.05, 0.09), left_label="", right_label="", extra=(),
                alt=None, alt_label="", alts=(), titles=None, marker_legend=True):
    """Aligned dot panels, one row per model pair: functional gap | behavioural gap(s).

    groups: [(group label, [(row label, d_pass_hat2, pass_rate_significant, d_words_pct,
    words_significant, *[(d, significant) per extra panel])])]. Left: difference in pass^2
    (B - A) over the tie band (|d| < tie[0] tie, < tie[1] tie band). Middle: median per-case
    change in words, %. extra: [(x label, decimals)] for further panels of a signed difference
    (e.g. an agent-specific drift measure), each symmetric around 0. A filled marker is a
    significant planned comparison (Wilcoxon + Holm); hollow is not. alt: optional second value
    per row for the left panel (rows in order, flattened over groups; None = no mark), drawn as a
    grey diamond, e.g. the same gap under a sensitivity reading; alt_label names it in the legend.
    alts: further such series, [(values, legend label, marker)], drawn after alt. titles: one
    title per panel, e.g. stating that no row (or every row) is significant; with
    marker_legend=False the filled/hollow legend is left out, for when the titles already say it.
    """
    series = ([(alt, alt_label, "D")] if alt else []) + list(alts)
    ys, labels, heads, y = [], [], [], 0.0
    for gi, (glabel, rows) in enumerate(groups):
        heads.append((y, glabel))
        y += 0.9
        for r in rows:
            ys.append((y, r))
            y += 1
        y += 0.35
    height = y - 0.35
    n_ax = 2 + len(extra)
    fig, axes = plt.subplots(1, n_ax, figsize=((0.9 if not extra else 1.0) * S.TEXT_WIDTH_IN,
                                               0.21 * height + 0.75),
                             sharey=True, gridspec_kw={"wspace": 0.08, "width_ratios":
                                                       [1.45] + [1] * (n_ax - 1) if extra else None})
    axl, axr, axx = axes[0], axes[1], list(axes[2:])
    for ax in axes[1:]:  # a group heading may run past the left panel; keep it visible
        ax.patch.set_visible(False)
    alt_vals = [a for vals, _, _ in series for a in vals if a is not None]
    lo = min(-tie[1] - 0.03, min([r[1] for _, r in ys] + alt_vals) - 0.03)
    hi = max(tie[1] + 0.03, max([r[1] for _, r in ys] + alt_vals) + 0.03)
    axl.axvspan(-tie[1], tie[1], color=GRID_BAND[1], lw=0, zorder=0)
    axl.axvspan(-tie[0], tie[0], color=GRID_BAND[0], lw=0, zorder=0)
    w = max(abs(r[3]) for _, r in ys) * 1.15
    for ax in axes:
        ax.axvline(0, color=S.AXIS, lw=0.8, zorder=1)
        ax.set_ylim(height, -0.6)
        ax.tick_params(axis="y", length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.grid(axis="x")
        ax.set_axisbelow(True)
    for yy, (lab, dh, hs, dw, ws, *ex) in ys:
        for ax, x, sig in ((axl, dh, hs), (axr, dw, ws), *[(a, d, sg) for a, (d, sg) in zip(axx, ex)]):
            ax.plot([0, x], [yy, yy], color=S.AXIS, lw=1, zorder=2)
            ax.scatter([x], [yy], s=34, zorder=3, color=MARK if sig else S.SURFACE,
                       edgecolors=MARK, linewidths=1.3)
    for k, (vals, _, mk) in enumerate(series):
        for (yy, _), a in zip(ys, vals):
            if a is not None:
                axl.scatter([a], [yy], s=30, zorder=4 + k, marker=mk, color=ALT_MARK,
                            edgecolors=S.SURFACE, linewidths=0.9)
    axl.set_yticks([yy for yy, _ in ys])
    axl.set_yticklabels([r[0] for _, r in ys])
    for yy, glabel in heads:
        axl.text(lo, yy + 0.25, glabel, ha="left", va="center", fontsize=8, style="italic",
                 color=S.INK_2, transform=axl.transData, clip_on=False, zorder=5)
    axl.set_xlim(lo, hi)
    axr.set_xlim(-w, w)
    axl.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 2)))
    axr.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 0) + "%"))
    axl.set_xlabel(left_label)
    axr.set_xlabel(right_label)
    for ax, title in zip(axes, titles or ()):
        ax.set_title(title, fontsize=8.5, color=S.INK, loc="left")
    for k, (ax, (xlabel, dec)) in enumerate(zip(axx, extra)):
        m = max(abs(r[5 + k][0]) for _, r in ys) * 1.2
        ax.set_xlim(-m, m)
        ax.xaxis.set_major_locator(plt.MaxNLocator(3, symmetric=True))
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _, d=dec: _num_pt(v, d)))
        ax.set_xlabel(xlabel)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    markers = [Line2D([], [], ls="", marker="o", ms=6, color=MARK, label="significativo (Holm)"),
               Line2D([], [], ls="", marker="o", ms=6, mfc=S.SURFACE, mec=MARK, label="não significativo")]
    handles = (markers if marker_legend else []) + [
        Patch(color=GRID_BAND[0], label=f"empate (< {_num_pt(tie[0], 2)})"),
        Patch(color=GRID_BAND[1], label=f"faixa de empate (< {_num_pt(tie[1], 2)})")]
    handles += [Line2D([], [], ls="", marker=mk, ms=5, color=ALT_MARK, label=lab)
                for _, lab, mk in series]  # last: legends fill by column, the pairs stay together
    ncol = (3 if series else 2) if not extra else (4 if len(handles) <= 4 else 3)
    lines = max(lab.count("\n") + 1 for lab in [left_label, right_label] + [x for x, _ in extra])
    # x labels fit a short figure, and a two-line label stays clear of the legend below
    fig.subplots_adjust(bottom=max(0.11, (0.5 + 0.14 * (lines - 1)) / fig.get_figheight()))
    fig.legend(handles=handles, loc="upper center", ncol=ncol,
               frameon=False,
               bbox_to_anchor=(0.5, 0.0), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


MARK = "#256abf"  # one-series marks (blue 500); identity is the row label, not a colour
GRID_BAND = ("#dcdbd5", "#efeee9")  # tie / tie band: neutral, recessive
ALT_MARK = "#898781"  # secondary reading of the same value (e.g. sensitivity): muted ink, diamond
BASE_MARK = "#898781"  # baseline in version-vs-baseline forms: muted ink; the version is MARK


def cost_scatter(points, name, ylabel, xlabel, legend=True):
    """points: [(label, cost, value, family, tier)]; x on a log scale, family hue, tier marker,
    every point labelled directly (six points). legend=False leaves the hue/marker key to the
    caption: the direct labels already name each model."""
    import math
    fig, ax = plt.subplots(figsize=(0.75 * S.TEXT_WIDTH_IN, 2.5))
    for lab, x, y, fam, tier in points:
        ax.scatter([x], [y], s=48, color=S.FAMILY_COLOR[fam], marker=S.TIER_MARKER[tier],
                   edgecolors=S.SURFACE, linewidths=1.2, zorder=3)
        ax.annotate(lab, (x, y), xytext=(7, 0), textcoords="offset points", va="center",
                    fontsize=8, color=S.INK)
    ax.set_xscale("log")
    xs = [p[1] for p in points]
    ax.set_xlim(min(xs) / 1.8, max(xs) * 3.2)
    ticks = [t for t in (0.01, 0.05, 0.1, 0.5, 1, 5, 10) if min(xs) / 1.8 <= t <= max(xs) * 3.2]
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 2 if v < 1 else 0)))
    ax.xaxis.set_minor_formatter(plt.NullFormatter())
    ys = [p[2] for p in points]
    pad = 0.04
    ax.set_ylim(math.floor((min(ys) - pad) * 20) / 20,
                min(1.0, math.ceil((max(ys) + pad) * 20) / 20))  # a rate never passes 1
    ax.yaxis.set_major_locator(plt.MaxNLocator(nbins=6, steps=[1, 2, 5, 10]))  # no 0,025 steps
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 2)))
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if not legend:
        return S.save(fig, name)
    from matplotlib.lines import Line2D
    fams = list(dict.fromkeys(p[3] for p in points))
    handles = [Line2D([], [], ls="", marker="s", ms=6, color=S.FAMILY_COLOR[f], label=f) for f in fams]
    handles += [Line2D([], [], ls="", marker=S.TIER_MARKER[t], ms=6, color=S.INK_MUTED, label=t)
                for t in ("forte", "pequeno")]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.0, 1.0), frameon=False,
              handletextpad=0.3)
    return S.save(fig, name)


# pass-rate bins for value_grid: darker = lower (failures carry the ink, as in case_heatmap)
RATE_BINS = [(0.95, "#e6f0fd", S.INK_MUTED), (0.85, "#b7d3f6", S.INK), (0.75, "#86b6ef", S.INK),
             (0.65, "#3987e5", "#ffffff"), (0.55, "#256abf", "#ffffff"), (0.0, "#184f95", "#ffffff")]


def _rate_bin(v):
    return next(b for b in RATE_BINS if v >= b[0] - 1e-9)


def value_grid(rows, columns, name, col_w=0.62, row_h=0.19, label_w=2.0):
    """Category x column grid of rates in [0, 1], value printed in each cell, binned blue ramp
    (no legend: the value is in the cell; the caption states darker = lower).
    rows: [(label, [value per column])]; columns: [(name, family)] (header in family hue)."""
    n = len(rows)
    top, bottom = 1.5, n + 0.15
    x0 = label_w / col_w
    width = x0 + len(columns) + 0.1
    fig = plt.figure(figsize=(width * col_w, (top + bottom) * row_h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(bottom, -top)
    ax.axis("off")
    gx, gy = GAP_IN / col_w, GAP_IN / row_h
    for j, (cname, fam) in enumerate(columns):
        ax.add_patch(Rectangle((x0 + j + gx / 2, -1.3), 1 - gx, 1.1, facecolor=S.FAMILY_COLOR[fam],
                               edgecolor="none"))
        ax.text(x0 + j + 0.5, -0.73, cname, ha="center", va="center", fontsize=8, color="#ffffff")
    for i, (lab, vals) in enumerate(rows):
        ax.text(x0 - 0.12, i + 0.52, lab, ha="right", va="center", fontsize=8, color=S.INK_2)
        for j, v in enumerate(vals):
            _, fill, ink = _rate_bin(v)
            ax.add_patch(Rectangle((x0 + j + gx / 2, i + gy / 2), 1 - gx, 1 - gy, facecolor=fill,
                                   edgecolor="none"))
            ax.text(x0 + j + 0.5, i + 0.52, _num_pt(v, 2), ha="center", va="center", fontsize=7.5,
                    color=ink)
    return S.save(fig, name)


def category_dots(rows, families, name, xlabel, lo=0.4, row_h=0.26, overall=None):
    """One row per category, one dot per family in its hue, on a common rate axis: comparing
    families within a row is a comparison of positions, not of shades. rows: [(label, [value per
    family])]; families in FAMILY_COLOR order. The dots of a row sit at small vertical offsets so
    equal values stay visible; a thin rule spans each row's range. Family key above the panel.
    overall: optional value per row over all models, drawn as a grey tick (for when the text
    quotes the pooled rate)."""
    from matplotlib.lines import Line2D
    n, k = len(rows), len(families)
    fig, ax = plt.subplots(figsize=(0.72 * S.TEXT_WIDTH_IN, row_h * n + 0.85))
    off = [(j - (k - 1) / 2) * 0.2 for j in range(k)]
    for i, (_, vals) in enumerate(rows):
        ax.plot([min(vals), max(vals)], [i, i], color=S.AXIS, lw=1.2, zorder=2)
        for j, (v, f) in enumerate(zip(vals, families)):
            ax.scatter([v], [i + off[j]], s=30, color=S.FAMILY_COLOR[f], edgecolors=S.SURFACE,
                       linewidths=0.8, zorder=3)
    if overall:
        ax.scatter(overall, range(n), s=110, marker="|", color=S.INK_2, linewidths=1.4, zorder=2.5)
    ax.set_xlim(lo, 1.02)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_yticks(range(n))
    ax.set_yticklabels([r[0] for r in rows])
    ax.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="x")
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 1)))
    ax.set_xlabel(xlabel)
    handles = [Line2D([], [], ls="", marker="o", ms=6, color=S.FAMILY_COLOR[f], label=f) for f in families]
    if overall:
        handles.append(Line2D([], [], ls="", marker="|", ms=8, mew=1.4, color=S.INK_2,
                              label="todos os modelos"))
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=len(handles),
              frameon=False, handletextpad=0.3, columnspacing=1.2, borderaxespad=0.2)
    return S.save(fig, name)


# --- forms added for the prompt experiment --------------------------------------------------

def _clean(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y")
    ax.set_axisbelow(True)


def k_profiles(panels, name, row_titles, col_titles, metrics, ylabel="", direct_labels=False):
    """Small multiples, one panel per (row, column): baseline vs version over an ordered set of
    estimators (e.g. pass@3, pass@1, pass^2, pass^3). panels[i][j] = (baseline values, version
    values). Two series only, so the version is the one-series blue and the baseline muted ink.
    direct_labels: name the two lines in the first panel, midway between the second and third
    estimators (clear of the axes), instead of a legend below the figure."""
    nr, nc = len(row_titles), len(col_titles)
    fig, axes = plt.subplots(nr, nc, figsize=(S.TEXT_WIDTH_IN, 1.55 * nr + 0.55), sharex=True,
                             sharey=True, gridspec_kw={"wspace": 0.12, "hspace": 0.32},
                             squeeze=False)
    allv = [v for row in panels for b, w in row for v in b + w]
    lo = max(0.0, (int(min(allv) * 10) - 0.5) / 10)
    xs = list(range(len(metrics)))
    for i in range(nr):
        for j in range(nc):
            ax = axes[i][j]
            b, w = panels[i][j]
            ax.plot(xs, b, color=BASE_MARK, lw=1.4, marker="o", ms=4.5, mfc=S.SURFACE, mew=1.2,
                    zorder=3)
            ax.plot(xs, w, color=MARK, lw=1.6, marker="o", ms=4.5, mec=S.SURFACE, mew=0.8,
                    zorder=4)
            ax.set_ylim(lo, 1.0)
            ax.set_xlim(-0.35, len(metrics) - 0.65)
            ax.set_xticks(xs)
            ax.set_xticklabels(metrics, fontsize=7.5)
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 1)))
            _clean(ax)
            if i == 0:
                ax.set_title(col_titles[j], fontsize=8.5, color=S.INK)
            if j == 0:
                ax.set_ylabel(row_titles[i] + ("\n" + ylabel if ylabel else ""))
    if direct_labels:
        ax = axes[0][0]
        b, w = panels[0][0]
        mid = lambda v: (v[1] + v[2]) / 2  # noqa: E731
        up = mid(b) >= mid(w)  # the higher line is labelled above, the lower one below
        for v, lab, above in ((mid(b), "baseline", up), (mid(w), "versão", not up)):
            ax.annotate(lab, (1.5, v), xytext=(0, 5 if above else -5), textcoords="offset points",
                        ha="center", va="bottom" if above else "top", fontsize=7.5, color=S.INK_2)
        return S.save(fig, name)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=BASE_MARK, marker="o", ms=4.5, mfc=S.SURFACE, label="baseline"),
               Line2D([], [], color=MARK, marker="o", ms=4.5, label="versão")]
    fig.legend(handles=handles, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 0.0), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


def _rows_axis(ax, groups, height):
    ax.set_ylim(height, -0.6)
    ax.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="x")
    ax.set_axisbelow(True)


def _layout(groups):
    ys, heads, y = [], [], 0.0
    for glabel, rows in groups:
        heads.append((y, glabel))
        y += 0.9
        for r in rows:
            ys.append((y, r))
            y += 1
        y += 0.35
    return ys, heads, y - 0.35


def _row_panel(groups, xlabel, width):
    """One row-dot panel with grouped rows: italic group heading, short row labels."""
    ys, heads, h = _layout(groups)
    fig, ax = plt.subplots(figsize=(width, 0.21 * h + 0.95))
    _rows_axis(ax, heads, h)
    ax.set_yticks([yy for yy, _ in ys])
    ax.set_yticklabels([r[0] for _, r in ys])
    ax.set_xlabel(xlabel)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 1)))
    return fig, ax, ys, heads


def _headings(ax, heads):
    x0 = ax.get_xlim()[0]
    for yy, glabel in heads:
        ax.text(x0, yy + 0.25, glabel, ha="left", va="center", fontsize=8, style="italic",
                color=S.INK_2, clip_on=False, zorder=5)


def net_dots(groups, name, xlabel, control_label, legend=True, values=False):
    """Net win rate per row, in [-1, 1], as a dot on a stem from 0.
    groups: [(group, [(label, value, is_control)])]; controls in muted ink. legend=False when the
    row labels already name the control (it is then drawn hollow, as the baseline is in the
    other version-vs-baseline forms); values: print each value beside its dot."""
    fig, ax, ys, heads = _row_panel(groups, xlabel, 0.72 * S.TEXT_WIDTH_IN)
    ax.axvline(0, color=S.AXIS, lw=0.8, zorder=1)
    for yy, (lab, v, ctrl) in ys:
        ax.plot([0, v], [yy, yy], color=S.AXIS, lw=1, zorder=2)
        if ctrl and not legend:
            ax.scatter([v], [yy], s=30, zorder=3, color=S.SURFACE, edgecolors=BASE_MARK, linewidths=1.2)
        else:
            ax.scatter([v], [yy], s=34, zorder=3, color=BASE_MARK if ctrl else MARK,
                       edgecolors=S.SURFACE, linewidths=0.9)
        if values:
            ax.annotate(_num_pt(v, 2), (v, yy), xytext=(6 if v >= 0 else -6, 0),
                        textcoords="offset points", ha="left" if v >= 0 else "right", va="center",
                        fontsize=7.5, color=S.INK_2)
    ax.set_xlim(-1, 1)
    ax.set_xticks([-1, -0.5, 0, 0.5, 1])
    _headings(ax, heads)
    if not legend:
        return S.save(fig, name)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], ls="", marker="o", ms=6, color=MARK, label="versão contra o baseline"),
               Line2D([], [], ls="", marker="o", ms=6, color=BASE_MARK, label=control_label)]
    fig.legend(handles=handles, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, -0.03), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


def dumbbells(groups, name, xlabel, direct_labels=False):
    """Baseline -> version rate per row, in [0, 1]. groups: [(group, [(label, base, version)])].
    direct_labels: name the two dots on the first row, each on its outer side, instead of a
    legend below the figure."""
    fig, ax, ys, heads = _row_panel(groups, xlabel, 0.72 * S.TEXT_WIDTH_IN)
    for yy, (lab, b, w) in ys:
        ax.plot([b, w], [yy, yy], color=S.AXIS, lw=1.2, zorder=2)
        ax.scatter([b], [yy], s=30, zorder=3, color=S.SURFACE, edgecolors=BASE_MARK, linewidths=1.2)
        ax.scatter([w], [yy], s=34, zorder=4, color=MARK, edgecolors=S.SURFACE, linewidths=0.9)
    ax.set_xlim(0, 1.02)
    _headings(ax, heads)
    if direct_labels:
        yy, (_, b, w) = ys[0]
        for v, lab, right in ((b, "baseline", b >= w), (w, "versão", w > b)):
            ax.annotate(lab, (v, yy), xytext=(7 if right else -7, 0), textcoords="offset points",
                        ha="left" if right else "right", va="center", fontsize=7.5, color=S.INK_2)
        return S.save(fig, name)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], ls="", marker="o", ms=6, mfc=S.SURFACE, mec=BASE_MARK, label="baseline"),
               Line2D([], [], ls="", marker="o", ms=6, color=MARK, label="versão")]
    fig.legend(handles=handles, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 0.0), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


# prompt versions in version-vs-baseline bar charts (reference categorical slots 1, 4, 7; family
# hues kept out so a version never reads as a model family). Amber is below 3:1 on white, so the
# bars always print their value.
VERSION_COLOR = ["#2a78d6", "#eda100", "#6250d6"]


def grouped_bars(panels, groups, series, name, base_label="baseline", ncols=None, group_w=0.8,
                 value_size=6.5, wspace=0.28):
    """Side-by-side panels sharing one grouping: per group (e.g. anchor) one bar for the baseline
    (muted ink) and one per version (VERSION_COLOR). panels: [(ylabel, values, marks, decimals,
    ylim)], values[g][s] and marks[g][s] (True prints an asterisk, e.g. significant vs baseline),
    s = 0 is the baseline. Every bar prints its value. ncols: panels per row (default: all in one
    row); group_w: width of a group of bars (1 = touching groups); value_size: value label pt;
    wspace: gap between panels (raise it when the y labels are long)."""
    ns = len(series)
    colors = [BASE_MARK] + VERSION_COLOR[:ns - 1]
    ncols = ncols or len(panels)
    nrows = -(-len(panels) // ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(S.TEXT_WIDTH_IN, 2.35 * nrows),
                             gridspec_kw={"wspace": wspace, "hspace": 0.3}, squeeze=False)
    w = group_w / ns
    for ax, (ylabel, vals, marks, dec, ylim) in zip(axes.flat, panels):
        for g in range(len(groups)):
            for s in range(ns):
                x = g + (s - (ns - 1) / 2) * w
                v = vals[g][s]
                ax.bar(x, v, width=w * 0.9, color=colors[s], zorder=3)
                ax.text(x, v + (ylim[1] - ylim[0]) * 0.015,
                        _num_pt(v, dec) + ("*" if marks[g][s] else ""),
                        ha="center", va="bottom", fontsize=value_size, color=S.INK_2, zorder=4)
        ax.set_xticks(range(len(groups)))
        ax.set_xticklabels(groups)
        ax.tick_params(axis="x", length=0)
        ax.set_ylim(*ylim)
        ax.set_ylabel(ylabel)
        if not dec:  # counts: integer ticks only, never a rounded 2.5
            ax.yaxis.set_major_locator(plt.MaxNLocator(nbins=5, integer=True))
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _, d=dec: _num_pt(v, 1 if d else 0)))
        _clean(ax)
    handles = [Rectangle((0, 0), 1, 1, color=c) for c in colors]
    fig.legend(handles, [base_label] + list(series[1:]), loc="upper center", ncol=ns,
               frameon=False, bbox_to_anchor=(0.5, 0.0), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


# outcome kinds of one segmented bar (categorical slots 1, 4, 7, 6 of the reference palette;
# the family hues magenta / orange / aqua are kept out so a part never reads as a model family)
PART_COLOR = ["#2a78d6", "#eda100", "#6250d6", "#008300"]
PART_INK = ["#ffffff", S.INK, "#ffffff", "#ffffff"]


def segmented_bars(rows, parts, name, xlabel="", label_w=1.1):
    """One horizontal bar per row, split into parts that add up to the same whole (e.g. the 9
    runs of a case group). rows: [(label, family or None, [count per part])]; parts: legend names
    in block order. Each block prints its count; a zero part draws nothing. Row labels in ink
    with a family-hue tick beside them, as in the other model figures."""
    n = len(rows)
    total = sum(rows[0][2])
    assert all(sum(v) == total for _, _, v in rows)
    fig, ax = plt.subplots(figsize=(0.8 * S.TEXT_WIDTH_IN, 0.27 * n + 0.75))
    gap = total * 0.006  # the 2 px surface gap between touching blocks
    for i, (lab, fam, vals) in enumerate(rows):
        x = 0
        for k, v in enumerate(vals):
            if v:
                ax.add_patch(Rectangle((x + gap / 2, i - 0.32), v - gap, 0.64, facecolor=PART_COLOR[k],
                                       edgecolor="none"))
                ax.text(x + v / 2, i, str(v), ha="center", va="center", fontsize=7.5, color=PART_INK[k])
            x += v
        if fam:
            ax.add_patch(Rectangle((-total * 0.035, i - 0.32), total * 0.012, 0.64,
                                   facecolor=S.FAMILY_COLOR[fam], edgecolor="none", clip_on=False))
    ax.set_xlim(0, total)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_yticks(range(n))
    ax.set_yticklabels([r[0] for r in rows])
    ax.tick_params(axis="y", length=0, pad=10)
    ax.set_xticks(range(0, total + 1, 3))
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_xlabel(xlabel)
    from matplotlib.patches import Patch
    fig.subplots_adjust(bottom=0.45 / fig.get_figheight())
    fig.legend(handles=[Patch(color=c, label=p) for c, p in zip(PART_COLOR, parts)],
               loc="upper center", ncol=len(parts), frameon=False, bbox_to_anchor=(0.55, 0.0),
               handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


def _tint(hex_color, f):
    """hex_color mixed with white: f = 0 keeps it, f = 1 is white."""
    rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * f):02x}" for c in rgb)


def stacked_bars(groups, parts, name, xlabel="", ref=None, width=None):
    """Grouped horizontal bars, each split in two stacked parts with different totals per row
    (e.g. calls on the required path + calls beyond it). groups: [(heading, [(row label, colour,
    [part 1, part 2])])]; the first part is drawn in the row colour, the second in a light tint
    of it, so the row keeps its version colour. Each block prints its value, the bar its total.
    parts: legend names, shown as neutral swatches. ref: (x, label) for a dashed vertical line."""
    fig, ax, ys, heads = _row_panel(groups, xlabel, width or 0.8 * S.TEXT_WIDTH_IN)
    xmax = max(sum(r[2]) for _, r in ys)
    gap = xmax * 0.004
    for yy, (lab, col, vals) in ys:
        x = 0
        for k, v in enumerate(vals):
            fc = col if k == 0 else _tint(col, 0.62)
            ax.add_patch(Rectangle((x + gap / 2, yy - 0.34), v - gap, 0.68, facecolor=fc,
                                   edgecolor="none", zorder=3))
            r, g, b = (int(fc[i:i + 2], 16) / 255 for i in (1, 3, 5))
            ink = "#ffffff" if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.45 else S.INK
            ax.text(x + v / 2, yy, _num_pt(v, 1), ha="center", va="center", fontsize=7, color=ink,
                    zorder=4)
            x += v
        ax.text(x + xmax * 0.015, yy, _num_pt(x, 1), ha="left", va="center", fontsize=7.5,
                color=S.INK, zorder=4)
    ax.set_xlim(0, xmax * 1.1)
    if ref:
        ax.axvline(ref[0], color=S.INK_2, lw=0.8, ls=(0, (3, 2)), zorder=2)
        ax.text(ref[0] + xmax * 0.012, heads[0][0] + 0.25, ref[1], ha="left", va="center",
                fontsize=7, color=S.INK_2, zorder=5)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: _num_pt(v, 0)))
    _headings(ax, heads)
    from matplotlib.patches import Patch
    fig.subplots_adjust(bottom=0.68 / fig.get_figheight())
    fig.legend(handles=[Patch(color=S.INK_2, label=parts[0]), Patch(color=_tint(S.INK_2, 0.62),
               label=parts[1])], loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 0.075), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


def dumbbell_panels(panels, rows, name, version_label="versão", row_h=0.3, ref=None, marks=None,
                    direct_labels=None):
    """Small multiples side by side, same rows in every panel: baseline (hollow, muted) ->
    version (filled, blue) per row. panels: [(title, x label, decimals, [(baseline, version) per
    row], optional (xmin, xmax) to put panels of one measure on a common scale)], the title naming
    the measure (two lines if needed); rows: row labels; version_label: legend name of the filled
    dot. Each panel keeps its own x scale (different measures). row_h: height per row, in inches.
    ref: optional (values per row, legend label), a property of the row drawn as a grey tick in
    every panel (e.g. a case's required path); None in values skips the row. marks: per panel, a
    flag per row; a flagged version dot gets an asterisk (e.g. significant against the baseline).
    direct_labels: index of the panel whose first row names its two dots, above them, instead of
    a legend below the figure (pick a panel where the two dots stand apart)."""
    n = len(rows)
    fig, axes = plt.subplots(1, len(panels), figsize=(S.TEXT_WIDTH_IN, row_h * n + 1.3), sharey=True,
                             gridspec_kw={"wspace": 0.18})
    for pi, (ax, (title, dec, vals, *lim)) in enumerate(zip(axes, panels)):
        if ref:
            for i, x in enumerate(ref[0]):
                if x is not None:
                    ax.scatter([x], [i], s=40, marker="|", color=S.INK_2, linewidths=1.3, zorder=1)
        for i, (b, w) in enumerate(vals):
            ax.plot([b, w], [i, i], color=S.AXIS, lw=1.2, zorder=2)
            ax.scatter([b], [i], s=30, zorder=3, color=S.SURFACE, edgecolors=BASE_MARK, linewidths=1.2)
            ax.scatter([w], [i], s=34, zorder=4, color=MARK, edgecolors=S.SURFACE, linewidths=0.9)
        if marks and marks[pi]:
            for i, ((b, w), m) in enumerate(zip(vals, marks[pi])):
                if m:
                    ax.annotate("*", (w, i), xytext=(5 if w >= b else -5, 1), textcoords="offset points",
                                ha="left" if w >= b else "right", va="center", fontsize=9, color=S.INK)
        if direct_labels == pi:
            b, w = vals[0]
            for v, lab in ((b, "baseline"), (w, version_label)):
                ax.annotate(lab, (v, 0), xytext=(0, 6), textcoords="offset points", ha="center",
                            va="bottom", fontsize=7.5, color=S.INK_2)
        allv = [v for p in vals for v in p]
        span = max(allv) - min(allv)
        ax.set_xlim(*(lim[0] if lim else (min(allv) - 0.25 * span, max(allv) + 0.25 * span)))
        ax.xaxis.set_major_locator(plt.MaxNLocator(3))
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _, d=dec: _num_pt(v, d)))
        ax.set_ylim(n - 0.5, -0.5)
        ax.tick_params(axis="y", length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.grid(axis="x")
        ax.set_axisbelow(True)
        ax.set_title(title, fontsize=8.5, color=S.INK, loc="left")
    axes[0].set_yticks(range(n))
    axes[0].set_yticklabels(rows)
    fig.subplots_adjust(bottom=0.3 / fig.get_figheight(), top=1 - 0.42 / fig.get_figheight())
    if direct_labels is not None and not ref:
        return S.save(fig, name)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], ls="", marker="o", ms=6, mfc=S.SURFACE, mec=BASE_MARK, label="baseline"),
               Line2D([], [], ls="", marker="o", ms=6, color=MARK, label=version_label)]
    if ref:
        handles.append(Line2D([], [], ls="", marker="|", ms=7, mew=1.3, color=S.INK_2, label=ref[1]))
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), frameon=False,
               bbox_to_anchor=(0.5, 0.0), handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)


RUN_MARK = ["o", "^", "s", "D"]  # outcome glyphs, paired with PART_COLOR so shape alone also reads


def run_matrix(rows, columns, parts, name, label_w=1.1):
    """Rows × columns grid with one glyph per run inside each cell (n runs side by side).
    rows: [(label, family or None, [[part index per run] per column])]; columns: column headings
    (may hold a newline); parts: legend names, indexed like PART_COLOR / RUN_MARK."""
    n, m = len(rows), len(columns)
    k = len(rows[0][2][0])
    fig, ax = plt.subplots(figsize=(0.62 * S.TEXT_WIDTH_IN, 0.26 * n + 0.45))
    for i, (_, fam, cells) in enumerate(rows):
        for j, runs in enumerate(cells):
            assert len(runs) == k
            ax.add_patch(Rectangle((j + 0.04, i - 0.42), 0.92, 0.84, facecolor="#f0efec", edgecolor="none"))
            for r, p in enumerate(runs):
                ax.scatter(j + (r + 1) / (k + 1), i, marker=RUN_MARK[p], s=34, color=PART_COLOR[p],
                           edgecolors="none", zorder=3)
        if fam:
            ax.add_patch(Rectangle((-0.12, i - 0.42), 0.04, 0.84, facecolor=S.FAMILY_COLOR[fam],
                                   edgecolor="none", clip_on=False))
    ax.set_xlim(0, m)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_yticks(range(n))
    ax.set_yticklabels([r[0] for r in rows])
    ax.set_xticks([j + 0.5 for j in range(m)])
    ax.set_xticklabels(columns)
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    ax.tick_params(axis="y", pad=10)
    for side in ax.spines.values():
        side.set_visible(False)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], marker=RUN_MARK[p], color=PART_COLOR[p], linestyle="none", markersize=6,
                      label=lab) for p, lab in enumerate(parts)]
    ax.legend(handles=handles, loc="upper center", ncol=len(parts) if len(parts) <= 3 else 2, frameon=False, bbox_to_anchor=(0.45, -0.01),
              handletextpad=0.3, columnspacing=1.3)
    return S.save(fig, name)


RUNG_FILL = ["#e6f0fd", "#86b6ef", "#256abf", "#0d366b"]  # ordinal ladder: sequential blue, low = light
RUNG_INK = [S.INK, S.INK, "#ffffff", "#ffffff"]


def rung_panels(dist, means, levels, name, titles, version_label="explanation contract", split_legend=False):
    """Two panels for one ordinal judge: (a) 100% stacked bars of rung counts per row (rows:
    [(label, [count per rung])]); (b) baseline (hollow) -> version (filled) mean rung per row
    (means: [(label, baseline, version)]). levels: rung names, low to high. split_legend: the rung
    key goes above panel (a), where it is read, and the two dots of (b) are named on its first
    row, instead of one mixed legend below the figure."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    na, nb = len(dist), len(means)
    fig, (axa, axb) = plt.subplots(2, 1, figsize=(0.85 * S.TEXT_WIDTH_IN, 0.28 * (na + nb) + 1.5),
                                   gridspec_kw={"height_ratios": [na, nb], "hspace": 0.7})
    for i, (_, counts) in enumerate(dist):
        tot, x = sum(counts), 0.0
        for k, c in enumerate(counts):
            w = c / tot
            if w:
                axa.add_patch(Rectangle((x + 0.002, i - 0.32), w - 0.004, 0.64, facecolor=RUNG_FILL[k],
                                        edgecolor="none"))
                if w >= 0.06:
                    axa.text(x + w / 2, i, str(c), ha="center", va="center", fontsize=7, color=RUNG_INK[k])
            x += w
    axa.set_xlim(0, 1)
    axa.set_ylim(na - 0.5, -0.5)
    axa.set_yticks(range(na))
    axa.set_yticklabels([d[0] for d in dist])
    axa.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}".replace(".", ",")))
    axa.set_xticks([0, 0.5, 1])
    for side in ("top", "right", "left"):
        axa.spines[side].set_visible(False)
    axa.tick_params(axis="y", length=0)
    axa.set_title(titles[0], fontsize=8.5, color=S.INK, loc="left")
    for i, (_, b, v) in enumerate(means):
        axb.plot([b, v], [i, i], color=S.AXIS, lw=1.2, zorder=2)
        axb.scatter([b], [i], s=30, zorder=3, color=S.SURFACE, edgecolors=BASE_MARK, linewidths=1.2)
        axb.scatter([v], [i], s=34, zorder=4, color=MARK, edgecolors=S.SURFACE, linewidths=0.9)
    axb.set_xlim(0, 3)
    axb.set_xticks(range(4))
    axb.set_ylim(nb - 0.5, -0.5)
    axb.set_yticks(range(nb))
    axb.set_yticklabels([m[0] for m in means])
    axb.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        axb.spines[side].set_visible(False)
    axb.grid(axis="x")
    axb.set_axisbelow(True)
    axb.set_title(titles[1], fontsize=8.5, color=S.INK, loc="left")
    handles = [Patch(color=c, label=f"{k} {lab}") for k, (c, lab) in enumerate(zip(RUNG_FILL, levels))]
    if split_legend:
        axa.set_title(titles[0], fontsize=8.5, color=S.INK, loc="left", pad=20)
        axa.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=4, frameon=False,
                   handletextpad=0.4, columnspacing=1.0, borderaxespad=0.1, fontsize=7.5)
        _, b, v = means[0]
        for x, lab, right in ((b, "baseline", b > v), (v, version_label, v >= b)):
            axb.annotate(lab, (x, 0), xytext=(7 if right else -7, 0), textcoords="offset points",
                         ha="left" if right else "right", va="center", fontsize=7.5, color=S.INK_2)
        return S.save(fig, name)
    handles += [Line2D([], [], ls="", marker="o", ms=6, mfc=S.SURFACE, mec=BASE_MARK, label="baseline"),
                Line2D([], [], ls="", marker="o", ms=6, color=MARK, label=version_label)]
    fig.legend(handles=handles, loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.55, 0.02),
               handletextpad=0.4, columnspacing=1.3)
    return S.save(fig, name)
