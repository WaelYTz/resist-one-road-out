"""One figure for the three claims of the entry (cover of the Discovery PDF and FINDINGS §1), from discovery/out only.

  A  the hazard gradient, sized honestly: WHP Q4 vs Q1 ratio of residents in single-egress pockets, crude and
     Mantel-Haenszel adjusted, with county-block 95% CIs (out/adjusted_ratios.csv from 14_adjusted.py; the
     within-urban and within-rural rows from out/burden_ratios_cb.csv, 22_burdens.py)
  B  the escape-route filter hides second exits: share of pocket residents whose second connection exists only in
     the classes the challenge's `roads` layer drops, by WHP quartile, tract-bootstrap CIs
     (out/class_filter_share.csv from 06_class_filter_share.py); routing islands (out/island_categories.csv)
  C  checked outside Overture: the OSM classes of the random WHP-Q4 sample and of the named communities, and the
     HPMS public-ownership count (out/official_validation.csv from 07_external_osm.py / 18_official_check.py)
Outputs: discovery/figs/summary_three_claims.png, discovery/out/fig_summary.csv (every plotted value)
Usage  : python -I discovery/23_summary_figure.py      (about 2 s)
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

DISC = Path(__file__).resolve().parent
OUT, FIGS = DISC / "out", DISC / "figs"
SURF, INK, INK2, MUTED, GRID, BASE = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
BLUE, BLUE_L, ORANGE, AQUA = "#2a78d6", "#86b6ef", "#eb6834", "#1baf7a"
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 8.6, "axes.edgecolor": BASE,
                     "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK})
NL = "\n"


def main():
    rows = []
    # ---- A: hazard gradient ----
    ar = pd.read_csv(OUT / "adjusted_ratios.csv")
    sel = (ar.metric == "pocket50") & (ar.quartiles == "pooled quartiles") & (ar.ci == "county-block bootstrap")
    br = pd.read_csv(OUT / "burden_ratios_cb.csv")

    def adj(method, a):
        r = ar[sel & (ar.method == method) & (ar.adjusted_for == a)].iloc[0]
        return r.ratio, r.ci_lo, r.ci_hi

    def bur(comp):
        r = br[(br.measure == "pocket residents") & (br.comparison == comp)].iloc[0]
        return r.ratio, r.ci_lo, r.ci_hi
    A = [("Crude", adj("crude", "none")),
         ("Same region and rural class", adj("MH", "region x rural")),
         ("... and same density tercile", adj("MH", "region x rural x density")),
         ("Same county", adj("MH", "county")),
         ("Urban-classified tracts only", bur("urban WHP Q4 vs urban WHP Q1")),
         ("Rural tracts only (Q4 vs Q1-Q3)", bur("rural WHP Q4 vs rural WHP Q1-Q3"))]
    rows += [dict(panel="A", label=k, value=v[0], ci_lo=v[1], ci_hi=v[2]) for k, v in A]

    # ---- B: filter ----
    cf = pd.read_csv(OUT / "class_filter_share.csv")
    Bq = cf[cf.group == "whp_q"].set_index("level").loc[["Q1", "Q2", "Q3", "Q4"]]
    rows += [dict(panel="B", label=q, value=r.share, ci_lo=r.ci_lo, ci_hi=r.ci_hi) for q, r in Bq.iterrows()]
    ic = pd.read_csv(OUT / "island_categories.csv")
    n_isl, n_cf = int(ic.islands.sum()), int(ic.islands[ic.category == "class_filter"].sum())
    rows += [dict(panel="B", label="routing islands", value=n_isl),
             dict(panel="B", label="islands from the filter", value=n_cf)]

    # ---- C: validation ----
    ov = pd.read_csv(OUT / "official_validation.csv")
    C = {}
    for smp, lab in (("random_q4", "Random high-hazard pockets ({n})"), ("named", "Named communities ({n})")):
        s = ov[(ov["sample"] == smp) & ov.osm_class.isin(["a", "b", "c"])]
        C[lab.format(n=len(s))] = [int((s.osm_class == k).sum()) for k in ("a", "c", "b")]
        rows += [dict(panel="C", label=f"{smp} {k}", value=int((s.osm_class == k).sum())) for k in ("a", "c", "b")]
    rq = ov[(ov["sample"] == "random_q4") & ov.off_class.isin(["A_off", "B_off", "C_off"])]
    n_off, k_off = len(rq), int(rq.off_class.isin(["A_off", "C_off"]).sum())
    rows += [dict(panel="C", label="random_q4 HPMS no public second exit", value=k_off),
             dict(panel="C", label="random_q4 HPMS resolved", value=n_off)]
    pd.DataFrame(rows).to_csv(OUT / "fig_summary.csv", index=False)

    fig = plt.figure(figsize=(7.6, 2.7), dpi=220)
    fig.patch.set_facecolor(SURF)

    # A (axes positions in figure fractions: left, bottom, width, height)
    ax = fig.add_axes([0.248, 0.165, 0.158, 0.665])
    y = np.arange(len(A))[::-1]
    for yi, (lab, (r, lo, hi)) in zip(y, A):
        c = MUTED if lo < 1 else BLUE
        ax.plot([lo, hi], [yi, yi], color=c, lw=2.0, solid_capstyle="butt")
        ax.plot([r], [yi], "o", color=c, ms=5.2, mec=SURF, mew=0.8)
        ax.text(9.2, yi, f"{r:.2f}x", va="center", ha="left", fontsize=7.8, color=INK)
    ax.axvline(1, color=INK2, lw=0.8, ls=(0, (3, 2)))
    ax.set_xscale("log")
    ax.set_xlim(0.6, 8.5)
    ax.set_xticks([1, 2, 4, 8])
    ax.set_xticklabels(["1", "2", "4", "8"])
    ax.minorticks_off()
    ax.set_yticks(y)
    ax.set_yticklabels([a[0] for a in A], fontsize=7.8)
    ax.set_ylim(-0.6, len(A) - 0.4)
    ax.set_xlabel("ratio (log scale), county-block 95% CI", fontsize=7.4)
    for s_ in ("top", "right", "left"):
        ax.spines[s_].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_facecolor(SURF)
    fig.text(0.012, 0.975, "1  More residents behind one link where" + NL + "    wildfire hazard is highest (Q4 vs Q1)",
             fontsize=8.8, fontweight="bold", va="top", color=INK)

    # B
    ax = fig.add_axes([0.535, 0.375, 0.155, 0.455])
    x = np.arange(4)
    v = 100 * Bq.share.values
    err = np.vstack([v - 100 * Bq.ci_lo.values, 100 * Bq.ci_hi.values - v])
    ax.bar(x, v, color=[BLUE_L, BLUE_L, BLUE_L, ORANGE], width=0.68)
    ax.errorbar(x, v, yerr=err, fmt="none", ecolor=INK2, elinewidth=1, capsize=2.2)
    for xi, vi, hi in zip(x, v, 100 * Bq.ci_hi.values):
        ax.text(xi, hi + 0.6, f"{vi:.1f}", ha="center", va="bottom", fontsize=7.2, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(["Q1" + NL + "low", "Q2", "Q3", "Q4" + NL + "high"], fontsize=7.6)
    ax.set_ylim(0, 24)
    ax.set_yticks([0, 5, 10, 15, 20])
    ax.set_ylabel("% of pocket residents", fontsize=7.4)
    ax.set_xlabel("wildfire-hazard quartile", fontsize=7.4)
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s_ in ("top", "right"):
        ax.spines[s_].set_visible(False)
    ax.set_facecolor(SURF)
    fig.text(0.478, 0.975, "2  The escape-route filter hides" + NL + "    the second exit, most in Q4",
             fontsize=8.8, fontweight="bold", va="top", color=INK)
    fig.text(0.478, 0.02, "Second way out exists only as service /" + NL + "track roads. The filter also creates" + NL
             + f"{n_cf:,} of {n_isl:,} routing islands.", fontsize=6.9, color=INK2, va="bottom")

    # C
    ax = fig.add_axes([0.745, 0.47, 0.225, 0.35])
    cols = [BLUE, BLUE_L, MUTED]
    labs = ["one way out in OSM too", "2nd way only private / gated / track", "public 2nd road that Overture lacks"]
    yy = [1, 0]
    for yi, (lab, cnt) in zip(yy, C.items()):
        tot, left = sum(cnt), 0.0
        for k, (n, col) in enumerate(zip(cnt, cols)):
            w = 100 * n / tot
            ax.barh(yi, w, left=left, color=col, height=0.5, label=labs[k] if yi == 1 else None)
            if n:
                ax.text(left + w / 2, yi, str(n), ha="center", va="center", fontsize=7.8,
                        color=SURF if col in (BLUE, MUTED) else INK)
            left += w
        ax.text(0, yi + 0.3, lab, ha="left", va="bottom", fontsize=7.4, color=INK2)
    ax.set_yticks([])
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 50, 100])
    ax.set_xticklabels(["0", "50", "100 %"], fontsize=7.4)
    ax.set_ylim(-0.3, 1.62)
    for s_ in ("top", "right", "left"):
        ax.spines[s_].set_visible(False)
    ax.set_facecolor(SURF)
    fig.text(0.735, 0.975, "3  Checked in current" + NL + "    OpenStreetMap", fontsize=8.8, fontweight="bold",
             va="top", color=INK)
    ax.legend(loc="upper left", bbox_to_anchor=(-0.03, -0.2), fontsize=6.9, frameon=False, handlelength=0.9,
              borderaxespad=0, labelspacing=0.2, handletextpad=0.4)
    fig.text(0.735, 0.02, f"Official HPMS public roads: {k_off} of {n_off} random" + NL
             + "pockets lack a public 2nd exit (upper bound).", fontsize=6.9, color=INK2, va="bottom")
    FIGS.mkdir(exist_ok=True)
    fig.savefig(FIGS / "summary_three_claims.png", facecolor=SURF)
    print(pd.DataFrame(rows).round(4).to_string(index=False))
    print(FIGS / "summary_three_claims.png")


if __name__ == "__main__":
    main()
