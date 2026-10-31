"""Figure for METHODOLOGY §4.5: the fitted transport curve in x = O / R̂ (weights of the best-scoring model).

All hinge features are drawn on one common x, as if their references coincided, so the curve shows the shape the
weights imply, not any single tract. The dashed line is the composite weight of an exact gap, (1/3)·max(0, 1 − x).
Usage: python -I docs/fig_curve.py [model name]  -> docs/figs/gap_curve.png
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
log = pd.read_csv(ROOT / "subs" / "log.csv")
mods = log[log["name"].str.match(r"m\d\d_") & log["public_score"].notna()]
name = sys.argv[1] if len(sys.argv) > 1 else mods.sort_values("public_score")["name"].iloc[0]
m = json.loads((ROOT / "subs" / f"{name}.json").read_text())
w = dict(zip(m["model"], m["weights"]))
x = np.linspace(0, 2.2, 400)
h = lambda s: np.maximum(0, 1 - x / s)  # noqa: E731
curve = (w["T_conc"] + w["T_bc"] + w["T_name"]) * h(1.0) + w["T_ctyte_m15"] * h(1.5)
fig, ax = plt.subplots(figsize=(6.4, 3.4), dpi=150)
ax.plot(x, curve, color="#1d3c6e", lw=2.2, label=f"fitted ({name.split('_')[0]}): sum of hinge terms")
ax.plot(x, h(1.0) / 3, color="#999", lw=1.4, ls="--", label="exact gap, composite weight 1/3")
ax.set_xlabel("x = Overture named-highway km / reconstructed reference km")
ax.set_ylabel("contribution to the tract score")
ax.set_xlim(0, 2.2); ax.set_ylim(0, 0.36)
ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=8.5)
ax.set_title("Transport term: partial gaps continue past x = 1 and end near x = 1.5", fontsize=9.5)
fig.tight_layout()
(ROOT / "docs" / "figs").mkdir(exist_ok=True)
fig.savefig(ROOT / "docs" / "figs" / "gap_curve.png")
print("-> docs/figs/gap_curve.png")
