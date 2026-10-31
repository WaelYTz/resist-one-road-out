"""Screen run-length-filtered boundary-coverage variants (bcov_run_<region>.parquet). Regions not built yet keep
the current T_bc (z = 0 there)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
src = open(ROOT / "research/roads/cands_roads.py").read().split("rows = []")[0]
ns = {"__file__": str(ROOT / "research/roads/cands_roads.py")}
exec(src, ns)
C, D, F, O, cands, screen, dy, R0 = ns["C"], ns["D"], ns["F"], ns["O"], ns["cands"], ns["screen"], ns["dy"], ns["R0"]
ok = (D.region == "eastern-ok").values
cty_te = sum(D[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te"]).values
parts = [pd.read_parquet(p) for p in sorted((ROOT / "research/roads").glob("bcov_run_*.parquet"))]
B = pd.concat(parts, ignore_index=True)
have = D.GEOID.isin(B.GEOID).values
b = D[["GEOID"]].merge(B, on="GEOID", how="left").fillna(0)
print("regions built:", sorted(D.region[have].unique()))
ref_bc = (D.bc_core + D.bc_cov1 + D.bc_cov2 + D.bc_cov3).values + cty_te * ok
T_bc = cands.ratio_gap(O, ref_bc) * (ref_bc > 0.05)
# sanity: W15 L60 must reproduce bc_cov1 / bc_cov2
m = have & C.sc
print("check L60 vs bc_cov1 max abs diff", float(np.abs(b.bw15_k1_L60.values[m] - D.bc_cov1.values[m]).max()))
rows = []
out = pd.read_parquet(ROOT / "research/roads/candidates.parquet")
for W in (15, 30):
    for L in (232, 500, 1000):
        r1 = D.bc_core.values + b[f"bw{W}_k1_L{L}"].values + b[f"bw{W}_k2_L{L}"].values + D.bc_cov3.values + cty_te * ok
        r1 = np.where(have, r1, ref_bc)
        T1 = cands.ratio_gap(O, r1) * (r1 > 0.05)
        k = f"T_bc_w{W}_L{L}"
        z = T1 - T_bc
        s = screen(C, T1, k); s2 = screen(C, z, k + "_diff", z / 3)
        s.update(diff_nz=s2["n_nonzero"], diff_orth=s2["orth_share"], gain_rmse_diff=s2.get("gain_rmse"),
                 undef_change=int(((r1 > 0.05) != (ref_bc > 0.05))[C.sc].sum()))
        rows.append(s); print(s); out[k] = T1
pd.DataFrame(rows).to_csv(ROOT / "research/roads/screen_bcrun.csv", index=False)
out.to_parquet(ROOT / "research/roads/candidates.parquet", index=False)
