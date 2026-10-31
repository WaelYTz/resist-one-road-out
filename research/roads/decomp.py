"""Per-region share of each top candidate's out-of-span moment + pairwise correlation of the top candidates."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research"))
from screen import ctx
C = ctx(); F = C.F
Z = pd.read_parquet(ROOT / "research/roads/candidates.parquet")
assert (Z.GEOID.values == F.GEOID.values).all()
k = C.keep
top = ["dTd_front", "dTd_all", "dTd_ob2", "dTd_hwyw", "dT_combo", "dTd_front_lo", "dT_hwyw_ca"]
P = {}
for c in top:
    z = Z[c].values
    beta = np.linalg.lstsq(C.X[k], z[k], rcond=None)[0]
    zp = np.where(F.water_only.values > 0, 0, z - C.X @ beta)
    P[c] = zp
    sh = {r: round(float((zp[C.sc & (F.region == r).values] * z[C.sc & (F.region == r).values]).sum() / (zp[C.sc] * z[C.sc]).sum()), 2)
          for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]}
    print(c, sh)
print(pd.DataFrame({c: P[c][C.sc] for c in top}).corr().round(2).to_string())
