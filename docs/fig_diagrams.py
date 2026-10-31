"""Schematic figures for docs/METHODOLOGY.md and the Documentation cover.

diagram_schematics.png (METHODOLOGY §5.2-5.3), three panels side by side:
  (a) the real tract 40017300802 (docs/figs/tract_40017300802.png): signed highways run just outside its boundary;
  (b) boundary effect: a reference highway lying exactly on a tract boundary is clipped into BOTH tracts; the Overture
      copy of the same road sits a few metres to one side and counts in one tract only;
  (c) concurrent routes: where I-35 and US-77 share one roadway, the reference holds one record per route, so the
      stretch counts twice; Overture holds one segment carrying both route numbers.
diagram_pipeline.png (cover and §1): data -> tables -> features -> probes -> weights and steps -> frozen spec -> CSV.
Usage: python -I docs/fig_diagrams.py  -> docs/figs/diagram_schematics.png, docs/figs/diagram_pipeline.png
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

FIG = Path(__file__).resolve().parent / "figs"
FIG.mkdir(exist_ok=True)
REF, OV, INK = "#c0392b", "#1d3c6e", "#222"

# ---- three panels side by side (7.0 in wide = the text width at 10 pt, so fonts print at their size) ----
fig, axs = plt.subplots(1, 3, figsize=(7.0, 2.25), dpi=220, gridspec_kw={"width_ratios": [1.0, 1.25, 1.25]})
ax = axs[0]
tract = FIG / "tract_40017300802.png"
if tract.exists():
    ax.imshow(plt.imread(tract)[22:-28, 62:-6])          # crop the axis labels of the source map
ax.axis("off")
ax.set_title("(a) Tract 40017300802 (Eastern OK):\nsigned highways (red) hug the boundary", fontsize=6.6)

ax = axs[1]
ax.add_patch(plt.Rectangle((0, 0), 5, 4, fc="#eef1f6", ec="#777"))
ax.add_patch(plt.Rectangle((5, 0), 5, 4, fc="#f6f1ea", ec="#777"))
ax.text(2.5, 3.45, "tract A", ha="center", fontsize=6.8)
ax.text(7.5, 3.45, "tract B", ha="center", fontsize=6.8)
ax.plot([5, 5], [0, 4], color=REF, lw=3.2)
ax.plot([5.35, 5.35], [0, 4], color=OV, lw=1.6)
ax.text(2.5, 1.7, "reference > 0\nOverture = 0\n→ scored gap 1", fontsize=6.3, ha="center", va="center")
ax.text(7.7, 1.7, "ratio ≈ 1\nno gap", fontsize=6.3, ha="center", va="center")
ax.text(5, -0.45, "red: reference highway on the boundary, counted in A and B\n"
        "blue: Overture copy ~5 m east, counted in B only", fontsize=5.6, ha="center", va="top")
ax.set_xlim(-0.2, 10.2); ax.set_ylim(-1.75, 4.1); ax.axis("off")
ax.set_title("(b) Boundary effect: we add signed routes\n0–1 m and 1–30 m outside the tract", fontsize=6.6)

ax = axs[2]
ax.plot([0, 3], [1.1, 2], color="#555", lw=1.5); ax.plot([0, 3], [2.9, 2], color="#555", lw=1.5)
ax.plot([3, 7], [2, 2], color=OV, lw=4)
ax.plot([7, 10], [2, 2.9], color="#555", lw=1.5); ax.plot([7, 10], [2, 1.1], color="#555", lw=1.5)
ax.text(0.0, 3.05, "I-35", fontsize=6.6); ax.text(0.0, 0.62, "US-77", fontsize=6.6)
ax.text(5, 2.3, "one roadway, 10 km\nroutes = [I-35, US-77]", ha="center", va="bottom", fontsize=6.0, color=OV)
ax.text(5, 0.25, "reference: 2 records × 10 km = 20 km\nOverture: 1 segment = 10 km\n"
        "→ each signed segment is weighted by\nits number of distinct routes", ha="center", va="top", fontsize=5.8)
ax.set_xlim(-0.2, 10.2); ax.set_ylim(-1.75, 4.1); ax.axis("off")
ax.set_title("(c) Concurrent routes count once\nper route in the reference", fontsize=6.6)
fig.subplots_adjust(left=0.01, right=0.99, top=0.84, bottom=0.02, wspace=0.06)
fig.savefig(FIG / "diagram_schematics.png"); plt.close(fig)

# ---- pipeline (cover): six boxes in one row ----
steps = [("Challenge data", "Overture roads, places,\nbuildings; tract polygons;\npermitted strata (§2)"),
         ("run_all.py, 9 steps", "per-tract tables in\nfeatures/ (~35 min)"),
         ("probes.py", "features f_j: rebuilt\nreferences → gap\nestimates (§5–6)"),
         ("probe submissions", "each public score =\none average over the\npublic tracts (§7)"),
         ("fit.py · gradprobe.py", "weights w_j, then steps\nc_k along measured\ndirections v_k (§7)"),
         ("make_submission.py", "frozen JSON spec\n→ submission CSV,\nrebuilt exactly (§10)")]
fig, ax = plt.subplots(figsize=(7.0, 1.16), dpi=220)
n, w, gap = len(steps), 1.0, 0.17
for i, (head, body) in enumerate(steps):
    x = i * (w + gap)
    hl = i in (3, 4)                                     # the leaderboard-calibration steps
    ax.add_patch(FancyBboxPatch((x, 0), w, 1, boxstyle="round,pad=0.0,rounding_size=0.06",
                                fc="#e8eef7" if hl else "#f4f4f4", ec=OV if hl else "#888", lw=0.9))
    ax.text(x + w / 2, 0.83, head, ha="center", va="center", fontsize=5.7, weight="bold", color=INK)
    ax.text(x + w / 2, 0.40, body, ha="center", va="center", fontsize=5.6, color=INK, linespacing=1.15)
    if i < n - 1:
        ax.annotate("", (x + w + gap - 0.01, 0.5), (x + w + 0.01, 0.5),
                    arrowprops=dict(arrowstyle="-|>", color="#555", lw=0.9, shrinkA=0, shrinkB=0))
ax.annotate("", (3 * (w + gap) + 0.25, 1.0), (4 * (w + gap) + 0.75, 1.0),
            arrowprops=dict(arrowstyle="-|>", color=OV, lw=0.8, ls="--", connectionstyle="arc3,rad=0.28"))
ax.text(3.5 * (w + gap) + 0.5, 1.33, "next probe chosen from the fitted model", ha="center", fontsize=5.4, color=OV)
ax.set_xlim(-0.03, n * (w + gap) - gap + 0.03); ax.set_ylim(-0.04, 1.47); ax.axis("off")
fig.subplots_adjust(left=0.005, right=0.995, top=0.99, bottom=0.01)
fig.savefig(FIG / "diagram_pipeline.png"); plt.close(fig)
print("-> docs/figs/diagram_schematics.png, docs/figs/diagram_pipeline.png")
