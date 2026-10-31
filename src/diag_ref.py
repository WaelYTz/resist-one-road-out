"""Plausibility check of transport-reference hypotheses against two facts the organiser published:
  * share of tracts with at least one undefined component (OK 21%, CA 37%, TX 28%, AZ 55%)
  * "the ratio of [Overture and TIGER named-highway length] ranges from 0.71 to 1.59 across the four study regions"
Neither number is used to fit anything; they only rule hypotheses in or out before a leaderboard probe.
Usage: python src/diag_ref.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import load  # noqa: E402

PUBLISHED_UNDEF = {"eastern-ok": 0.21, "maricopa-az": 0.55, "northern-ca": 0.37, "south-central-tx": 0.28}


def references(d: pd.DataFrame) -> dict[str, pd.Series]:
    S = lambda b, c, cg=("nm", "te", "lo"): sum(d[f"r2_{b}_{c}_{x}"] for x in cg)  # noqa: E731
    base = S("in", "SIG2") + S("ob", "SIG2")
    conc = d["r4_in_conc"] + d["r4_ob_conc"] + d["r4_oo_conc"]
    cty = S("in", "CTY") + S("ob", "CTY")
    ok = (d["region"] == "eastern-ok").astype(float)
    refs = {
        "signed (v3)": base,
        "signed + 0-1m": base + d["r4_oo_km"],
        "signed x1.5": 1.5 * base,
        "concurrency": conc,
        "concurrency + OK county": conc + ok * cty,
        "concurrency + 0.5 OK county": conc + 0.5 * ok * cty,
        "concurrency + OK county tertiary": conc + ok * (S("in", "CTY", ("nm", "te")) + S("ob", "CTY", ("nm", "te"))),
    }
    if "bc_core" in d:
        refs["boundary coverage + OK county tertiary"] = (d["bc_core"] + d["bc_cov1"] + d["bc_cov2"] + d["bc_cov3"]
                                                          + ok * (S("in", "CTY", ("nm", "te")) + S("ob", "CTY", ("nm", "te"))))
    return refs


def main():
    d = load()
    d = d[d["region"].isin(PUBLISHED_UNDEF)].reset_index(drop=True)
    O = d["rd_km_named"]
    rows = []
    for name, R in references(d).items():
        for r, g in d.groupby("region"):
            m = g.index
            D = R[m] > 0.05
            T = np.where(D, 1 - np.minimum(1, O[m] / np.maximum(R[m], 1e-9)), 0)
            rows.append({"reference": name, "region": r, "undef": round(1 - D.mean(), 3),
                         "O/R": round(O[m].sum() / R[m].sum(), 2), "meanT_def": round(T[D].mean(), 3)})
    t = pd.DataFrame(rows).pivot(index="reference", columns="region")
    print("published undefined:", PUBLISHED_UNDEF, "| published O/R range 0.71-1.59")
    print(t.to_string())


if __name__ == "__main__":
    main()
