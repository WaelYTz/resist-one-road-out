"""Undefined counts (official OK 253, AZ 869, CA 218, TX 1704) under the run-length boundary references."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research"))
from screen import ctx
C = ctx(); D = C.D
ok = (D.region == "eastern-ok").values
cty_te = sum(D[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te"]).values
B = pd.concat([pd.read_parquet(p) for p in (ROOT / "research/roads").glob("bcov_run_*.parquet")])
b = D[["GEOID"]].merge(B, on="GEOID", how="left")
OFF = {"eastern-ok": 253, "maricopa-az": 869, "northern-ca": 218, "south-central-tx": 1704}
ref_bc = (D.bc_core + D.bc_cov1 + D.bc_cov2 + D.bc_cov3).values + cty_te * ok
rows = [{"ref": "T_bc (L60)", **{r: int((ref_bc[(D.region == r).values & C.sc] <= 0.05).sum()) - n for r, n in OFF.items()}}]
for W in (15, 30):
    for L in (232, 1000):
        r1 = D.bc_core.values + b[f"bw{W}_k1_L{L}"].values + b[f"bw{W}_k2_L{L}"].values + D.bc_cov3.values + cty_te * ok
        rows.append({"ref": f"w{W}_L{L}", **{r: (int((r1[(D.region == r).values & C.sc] <= 0.05).sum()) - n) if b[f"bw{W}_k1_L{L}"][(D.region == r).values].notna().any() else None for r, n in OFF.items()}})
print(pd.DataFrame(rows).to_string(index=False))
