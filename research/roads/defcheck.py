"""Plausibility: undefined-transport counts per region under each reference hypothesis vs the official counts
(OK 253, AZ 869, CA 218, TX 1704; NOTES 'Target formula'), and where the implied composite change sits."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "roads"))
import importlib
src = open(ROOT / "research/roads/cands_roads.py").read().split("rows = []")[0]
ns = {"__file__": str(ROOT / "research/roads/cands_roads.py")}
exec(src, ns)
C, D, d, R0, u = ns["C"], ns["D"], ns["d"], ns["R0"], ns["u"]
OFF = {"eastern-ok": 253, "maricopa-az": 869, "northern-ca": 218, "south-central-tx": 1704}
hyp = {"R0": R0, "cur": R0 + u("cur"), "front": R0 + u("front"), "front_lo": R0 + u("front", ("lo",)),
       "hwyw": R0 + u("hwyw"), "old": R0 + u("old"), "edge_cov": R0 + 1.2 * d.e_cov.values,
       "ob2": R0 + D.ob2_sig.values}
rows = []
for k, R in hyp.items():
    row = {"hyp": k}
    for r, n in OFF.items():
        m = (D.region == r).values & C.sc
        und = int((R[m] <= 0.05).sum())
        row[r] = f"{und} ({und - n:+d})"
    newdef = (R0 <= 0.05) & (R > 0.05) & C.sc
    row["newly_defined"] = int(newdef.sum())
    row["newdef_T1_gt_.5"] = int((newdef & (ns["cands"].ratio_gap(ns["O"], R) > 0.5)).sum())
    rows.append(row)
print(pd.DataFrame(rows).to_string(index=False))
