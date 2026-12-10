"""Draw Figures 2-4 of the paper as vector PDFs.

The numbers are copied from the data tables under each figure caption in
paper/paper.md (Sections 6.1 and 6.4). No API calls, no model runs.
Usage: python3 make_figures.py OUTDIR
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
OUT.mkdir(parents=True, exist_ok=True)

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, MUTED, GRID = "#1a1a1a", "#666666", "#dddddd"
LOOP, PROG = BLUE, ORANGE

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["TeX Gyre Termes", "Nimbus Roman", "Times New Roman", "Times", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 8,
    "axes.edgecolor": MUTED,
    "axes.labelcolor": INK,
    "axes.linewidth": 0.6,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "xtick.labelcolor": INK,
    "ytick.labelcolor": INK,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "legend.frameon": False,
    "pdf.fonttype": 42,
})


def clean(ax, grid_axis="x"):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.5)
    ax.set_axisbelow(True)


# ---------------------------------------------------------------- Figure 2
# Pass rules: point estimate, 95% CI, threshold. Action-required pairs.
def fig2():
    fig, axes = plt.subplots(1, 4, figsize=(6.5, 1.9),
                             gridspec_kw={"width_ratios": [1.1, 1, 1, 1]})
    rows = ["Test 2", "Test 1"]  # bottom to top
    y = {"Test 1": 1, "Test 2": 0}

    def ci_panel(ax, title, data, thr, thr_label, xlim, fmt, extra=None):
        for t, (pt, lo, hi, ok) in data.items():
            ax.plot([lo, hi], [y[t], y[t]], color=INK, linewidth=1.2, solid_capstyle="round")
            ax.plot(pt, y[t], "o", markersize=4.5, color=INK if ok else "white",
                    markeredgecolor=INK, markeredgewidth=1)
            near_left = (lo - xlim[0]) < 0.25 * (xlim[1] - xlim[0])
            ax.annotate(fmt(pt, lo, hi) + ("" if ok else "  fail"), (lo if near_left else pt, y[t]),
                        xytext=(3 if near_left else 0, 6), textcoords="offset points",
                        ha="left" if near_left else "center",
                        fontsize=6.5, color=INK)
        ax.axvline(thr, color=MUTED, linestyle="--", linewidth=0.8)
        ax.text(thr, 1.62, thr_label, ha="center", va="bottom", fontsize=6.5, color=MUTED)
        if extra:
            extra(ax)
        ax.set_xlim(*xlim)
        ax.set_ylim(-0.5, 1.6)
        ax.set_yticks([0, 1])
        ax.set_yticklabels(rows if ax is axes[0] else ["", ""])
        ax.set_title(title, fontsize=8, color=INK, pad=12)
        clean(ax)

    pp = lambda p, lo, hi: f"{p:+.2f} [{lo:+.2f}, {hi:+.2f}]"
    rt = lambda p, lo, hi: f"{p:.3f} [{lo:.3f}, {hi:.3f}]"
    ci_panel(axes[0], "Success difference (pp)",
             {"Test 1": (-1.39, -5.07, 1.69, False), "Test 2": (-0.20, -2.17, 1.67, True)},
             -5, "LB > −5", (-7.5, 4.5), pp)

    def third(ax):
        ax.axvline(1 / 3, color=MUTED, linestyle=":", linewidth=0.8)
        ax.text(1 / 3, 1.62, "1/3", ha="center", va="bottom", fontsize=6.5, color=MUTED)

    ci_panel(axes[1], "Cost ratio",
             {"Test 1": (0.1912, 0.1479, 0.2347, True), "Test 2": (0.2035, 0.1604, 0.2522, True)},
             1, "UB < 1", (0, 1.15), rt, third)
    ci_panel(axes[2], "Median time ratio",
             {"Test 1": (0.2783, 0.2626, 0.3015, True), "Test 2": (0.2911, 0.2743, 0.3096, True)},
             1, "UB < 1", (0, 1.15), rt)

    # Do-nothing requests whose end state changed: program vs loop.
    ax = axes[3]
    counts = {"Test 1": (4, 8, 79, True), "Test 2": (5, 4, 90, False)}
    h = 0.32
    for t, (prog, loop, n, ok) in counts.items():
        ax.barh(y[t] + h / 2 + 0.02, prog, height=h, color=PROG)
        ax.barh(y[t] - h / 2 - 0.02, loop, height=h, color=LOOP)
        ax.text(prog + 0.2, y[t] + h / 2 + 0.02, f"program {prog}", va="center", fontsize=6.5, color=INK)
        ax.text(loop + 0.2, y[t] - h / 2 - 0.02, f"loop {loop}", va="center", fontsize=6.5, color=INK)
        ax.text(15.8, y[t], f"of {n}" + ("" if ok else "\nfail"), va="center", ha="right",
                fontsize=6.5, color=INK)
    ax.set_xlim(0, 16)
    ax.set_ylim(-0.5, 1.6)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["", ""])
    ax.set_title("Do-nothing changes", fontsize=8, color=INK, pad=12)
    ax.text(8, 1.62, "rule: program ≤ loop", ha="center", va="bottom", fontsize=6.5, color=MUTED)
    clean(ax)
    fig.tight_layout(w_pad=0.8)
    fig.savefig(OUT / "fig2.pdf")
    plt.close(fig)


# ---------------------------------------------------------------- Figure 3
def fig3():
    rows = [  # fresh input, output, cache write, cache read (USD per task)
        ("Test 1, loop", 0.000017, 0.005731, 0.004309, 0.003936, 0.013993),
        ("Test 1, program", 0.000114, 0.002137, 0.000071, 0.000544, 0.002865),
        ("Test 2, loop", 0.000017, 0.005474, 0.004536, 0.003955, 0.013982),
        ("Test 2, program", 0.000358, 0.002291, 0.000145, 0.000721, 0.003515),
    ]
    comps = [("Fresh input", AQUA), ("Output", BLUE), ("Cache write", ORANGE), ("Cache read", YELLOW)]
    # Draw order: output, cache write, cache read, fresh input (fresh is tiny).
    order = [1, 2, 3, 0]
    fig, ax = plt.subplots(figsize=(6.5, 1.9))
    ys = [3, 2, 0.8, -0.2]
    for (label, *vals, total), yy in zip(rows, ys):
        left = 0.0
        for k in order:
            v = vals[k] * 1000  # thousandths of a dollar
            ax.barh(yy, v, left=left, height=0.62, color=comps[k][1],
                    edgecolor="white", linewidth=1)
            left += v
        ax.text(left + 0.15, yy, f"${total:.4f}", va="center", fontsize=7, color=INK)
    ax.set_yticks(ys)
    ax.set_yticklabels([r[0] for r in rows])
    ax.set_xlim(0, 16)
    ax.set_xlabel("Cost per task (thousandths of a US dollar)")
    handles = [plt.Rectangle((0, 0), 1, 1, color=comps[k][1]) for k in order]
    ax.legend(handles, [comps[k][0] for k in order], ncol=4, loc="lower right",
              bbox_to_anchor=(1.0, 1.0), fontsize=7, handlelength=1.2, columnspacing=1.2)
    clean(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig3.pdf")
    plt.close(fig)


# ---------------------------------------------------------------- Figure 4
def fig4():
    calls = list(range(9))
    data = {
        "Test 1": {"loop": [4, 2, 110, 312, 102, 23, 8, 16, 4],
                   "program": [4, 574, 3, 0, 0, 0, 0, 0, 0]},
        "Test 2": {"loop": [0, 0, 105, 310, 126, 19, 4, 10, 7],
                   "program": [0, 479, 99, 3, 0, 0, 0, 0, 0]},
    }
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 2.0), sharey=True)
    w = 0.4
    for ax, (test, d) in zip(axes, data.items()):
        for off, arm, color in ((-w / 2, "loop", LOOP), (w / 2, "program", PROG)):
            vals = d[arm]
            ax.bar([c + off for c in calls], vals, width=w - 0.04, color=color,
                   label="Loop" if arm == "loop" else "Program writer")
            for c, v in zip(calls, vals):
                if v:
                    ax.text(c + off, v + 8, str(v), ha="center", va="bottom", fontsize=5.5, color=INK)
        ax.set_xticks(calls)
        ax.set_xlabel("Model calls per task")
        ax.set_title(test, fontsize=8, color=INK)
        clean(ax, "y")
    axes[0].set_ylabel("Requests (of 581)")
    axes[0].set_ylim(0, 640)
    axes[1].legend(loc="upper right", fontsize=7)
    fig.tight_layout(w_pad=1.5)
    fig.savefig(OUT / "fig4.pdf")
    plt.close(fig)


fig2()
fig3()
fig4()
print("wrote", *(OUT / f"fig{i}.pdf" for i in (2, 3, 4)))
