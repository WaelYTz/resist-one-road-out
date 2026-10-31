"""Defined-only variants: extra reference length added only where R0 already defines T (undefined counts unchanged)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
src = open(ROOT / "research/roads/cands_roads.py").read().split("rows = []")[0]
ns = {"__file__": str(ROOT / "research/roads/cands_roads.py")}
exec(src, ns)
C, D, d, R0, u, dy, screen = ns["C"], ns["D"], ns["d"], ns["R0"], ns["u"], ns["dy"], ns["screen"]
df0 = (R0 > 0.05).astype(float)
V = {"dTd_hwyw": u("hwyw"), "dTd_front": u("front"), "dTd_front_lo": u("front", ("lo",)), "dTd_ob2": D.ob2_sig.values,
     "dTd_cur": u("cur"), "dTd_edge": 1.2 * d.e_cov.values, "dTd_all": u("hwyw") + u("front", ("lo",)) + u("cur") + 1.2 * d.e_cov.values}
rows = []
out = pd.read_parquet(ROOT / "research/roads/candidates.parquet")
for k, add in V.items():
    z = dy(R0 + add * df0)[0]
    s = screen(C, z, k, z); s["sum_abs_z"] = round(float(np.abs(z[C.sc]).sum()), 2); s["n_big"] = int((np.abs(z[C.sc]) > 0.1).sum())
    s50 = screen(C, z, k, 0.5 * z); s["gain_rmse_half"] = s50["gain_rmse"]
    rows.append(s); print(s); out[k] = np.nan_to_num(z)
pd.DataFrame(rows).to_csv(ROOT / "research/roads/screen_variants2.csv", index=False)
out.to_parquet(ROOT / "research/roads/candidates.parquet", index=False)
