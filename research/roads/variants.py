"""Count-consistent variants of idea (a): add only where the official undefined count leaves room."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
pd.set_option("display.width", 250)
src = open(ROOT / "research/roads/cands_roads.py").read().split("rows = []")[0]
ns = {"__file__": str(ROOT / "research/roads/cands_roads.py")}
exec(src, ns)
C, D, d, R0, u, dy, screen, O, cands = ns["C"], ns["D"], ns["d"], ns["R0"], ns["u"], ns["dy"], ns["screen"], ns["O"], ns["cands"]
reg = D.region.values
isr = lambda r: (reg == r)  # noqa
OFF = {"eastern-ok": 253, "maricopa-az": 869, "northern-ca": 218, "south-central-tx": 1704}
V = {
    "dT_cur_tx": R0 + u("cur") * isr("south-central-tx"),
    "dT_hwyw_ca": R0 + u("hwyw") * isr("northern-ca"),
    "dT_front_lo_tx": R0 + u("front", ("lo",)) * isr("south-central-tx"),
    "dT_combo": R0 + u("cur") + u("hwyw") * isr("northern-ca") + u("front", ("lo",)) * isr("south-central-tx"),
}
rows = []
for k, R in V.items():
    z, T1, D1 = dy(R)
    s = screen(C, z, k, z)
    for r, n in OFF.items():
        m = isr(r) & C.sc
        s[r[:2] + "_undef_vs_off"] = int((R[m] <= 0.05).sum()) - n
    s["sum_abs_z"] = round(float(np.abs(z[C.sc]).sum()), 2); s["n_big"] = int((np.abs(z[C.sc]) > 0.1).sum())
    rows.append(s); print(s)
    ns["cand"][k] = z
pd.DataFrame(rows).to_csv(ROOT / "research/roads/screen_variants.csv", index=False)
# where does dT_hwyw put its big changes?
z, T1, D1 = dy(R0 + u("hwyw"))
big = np.abs(z) > 0.1
t = pd.DataFrame({"GEOID": D.GEOID, "region": reg, "O": O.round(2), "R0": R0.round(2), "hwyw": u("hwyw").round(2),
                  "hwyw_lo": u("hwyw", ("lo",)).round(2), "T1": T1.round(2), "dy": z.round(3), "m14": C.yh.round(3)})[big & C.sc]
print(t.groupby("region").size()); print(t.sort_values("dy", ascending=False).head(15).to_string(index=False))
out = pd.read_parquet(ROOT / "research/roads/candidates.parquet")
for k in V: out[k] = np.nan_to_num(ns["cand"][k])
out.to_parquet(ROOT / "research/roads/candidates.parquet", index=False)
