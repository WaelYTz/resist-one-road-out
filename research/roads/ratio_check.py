"""Published Overture/reference length ratio per region (0.71-1.59) under each hypothesis (tract sums, like diag_ref)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
src = open(ROOT / "research/roads/cands_roads.py").read().split("rows = []")[0]
ns = {"__file__": str(ROOT / "research/roads/cands_roads.py")}
exec(src, ns)
C, D, d, R0, u, O = ns["C"], ns["D"], ns["d"], ns["R0"], ns["u"], ns["O"]
H = {"R0": R0, "+front": R0 + u("front"), "+front_lo": R0 + u("front", ("lo",)), "+hwyw": R0 + u("hwyw"),
     "+cur": R0 + u("cur"), "+ob2": R0 + D.ob2_sig.values, "+edge": R0 + 1.2 * d.e_cov.values}
rows = []
for k, R in H.items():
    row = {"hyp": k}
    for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]:
        m = (D.region == r).values & C.sc
        row[r] = round(O[m].sum() / R[m].sum(), 3)
    rows.append(row)
print(pd.DataFrame(rows).to_string(index=False))
