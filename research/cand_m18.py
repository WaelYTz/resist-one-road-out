"""Candidate directions at base m18_step: overlap with measured directions and the share of new information.

Builds the out-of-span vector (gradprobe.custom_vector, as probe_custom.py) of every candidate at m18 without writing
probes, then reports for each: nonzero tracts, |corr| with each measured out-of-span direction, and the share of its
variance not explained by the measured ones (what a probe can still learn).
Usage: python -I research/cand_m18.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gradprobe import custom_vector, directions  # noqa: E402
from lbcal import SCORED, SUBS  # noqa: E402
from probes import feature_table  # noqa: E402

F = feature_table()
sc = F["region"].isin(SCORED).values
keep = sc & (F["water_only"].values == 0)
_, X, _, _ = directions(F, "m12_blend")
yh = np.load(SUBS / "m18_step.npy")

def col(path, c):
    z = pd.read_parquet(ROOT / path).set_index("GEOID")[c].reindex(F["GEOID"].values).fillna(0).values
    return custom_vector(F, X, yh, np.where(sc, z, 0.0))

FR = "research/friday_candidates.parquet"
cands = {f"ours_{c}": col(FR, c) for c in ["front", "ob2", "bcrun", "hwyw", "firehole", "anchor", "combo", "estab_bq"]}
for n in ["school_sites", "bnd_side30", "fire_bldfar", "bnd_unsrural", "rucc"]:
    cands[f"his_{n}"] = np.load(SUBS / f"q_m18_{n}_v.npy")
measured = {n: np.load(SUBS / f"{n}_v.npy") for n in
            ["q_m17_fire_civic", "q_m17_fire_settle", "q_m17_cbp_bq", "q_m17_cbp_blg",
             "q_m13_divisor", "q_m13_dens", "q_m13_log_pop", "q_m13_cal"]}
M = np.array([v[keep] for v in measured.values()]).T
rows = []
for n, v in cands.items():
    x = v[keep]
    beta = np.linalg.lstsq(M, x, rcond=None)[0]
    new = 1 - np.var(x - M @ beta) * 0 - (np.var(M @ beta) / np.var(x))
    cor = {k: np.corrcoef(x, m[keep])[0, 1] for k, m in measured.items()}
    top = max(cor, key=lambda k: abs(cor[k]))
    rows.append(dict(cand=n, nonzero=int((np.abs(v[sc]) > 1e-9).sum()), new_share=round(float(new), 3),
                     max_corr=f"{cor[top]:+.2f} {top.replace('q_m1', 'm1')}"))
print(pd.DataFrame(rows).to_string(index=False))
C = np.corrcoef(np.array([v[keep] for v in cands.values()]))
names = list(cands)
print("\ncandidate pairs with |corr| > 0.3:")
for i in range(len(names)):
    for j in range(i + 1, len(names)):
        if abs(C[i, j]) > 0.3:
            print(f"  {names[i]:18s} {names[j]:18s} {C[i, j]:+.2f}")
