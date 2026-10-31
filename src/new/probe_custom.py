"""Gradient probe at a base model along a new tract feature, outside the feature span (same rule as gradprobe custom).

The feature comes from a parquet with GEOID and one column (features/new/cand_<name>.parquet, column <col>).
Usage: python -I src/new/probe_custom.py BASE NAME PARQUET COL [--eps 0.001]
Writes subs/q_<base>_<name>.{csv,npy,json} and subs/q_<base>_<name>_v.npy plus a log row (as gradprobe.py does).
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gradprobe import FEATS_FROM, custom_vector, directions  # noqa: E402
from lbcal import SCORED, SUBS, write_sub  # noqa: E402
from probes import feature_table  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("base"); ap.add_argument("name"); ap.add_argument("parquet"); ap.add_argument("col")
ap.add_argument("--eps", type=float, default=0.001)
a = ap.parse_args()
F = feature_table()
sc = F["region"].isin(SCORED).values
feats, X, D, lam = directions(F, "m12_blend")
yh = np.load(SUBS / f"{a.base}.npy")
z = pd.read_parquet(a.parquet).set_index("GEOID")[a.col].reindex(F["GEOID"].values).fillna(0).values
z = np.where(sc, z, 0.0)
v = custom_vector(F, X, yh, z)
p = yh + a.eps * v
assert p.min() >= 0 and p.max() <= 1, "perturbation leaves [0, 1]: lower --eps"
name = f"q_{a.base.split('_')[0]}_{a.name}"
write_sub(pd.Series(p, index=F["GEOID"].values), name,
          note=f"gradient probe at {a.base} along {a.name} outside the feature span, eps {a.eps}",
          meta={"grad_probe": a.base, "dir": a.name, "eps": a.eps, "span": FEATS_FROM, "source": f"{a.parquet}:{a.col}"})
np.save(SUBS / f"{name}_v.npy", v)
keep = sc & (F["water_only"].values == 0)
print(name, f"eps {a.eps}; out-of-span share {np.sqrt(np.mean(v[keep]**2))/1:.3f} (unit rms); nonzero {int((np.abs(v[sc])>1e-9).sum())};"
      f" max|v| {np.abs(v).max():.2f}; corr(v, z) {np.corrcoef(v[keep], z[keep])[0,1]:.3f}")
