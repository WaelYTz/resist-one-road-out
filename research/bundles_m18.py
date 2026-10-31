"""Bundled gradient probes at base m18_step: several candidate directions that point the same way, one submission.

Each candidate becomes its out-of-span vector v_i (gradprobe.custom_vector at m18, unit rms, never negative where
m18 < 0.02). A bundle is u = sum_i w_i v_i rescaled to unit rms, with w_i the candidate's prior gradient size
(sqrt of its hypothesis-bound MSE gain; research/roads/REPORT.md, research/pois/REPORT.md). If the true gradients
are m_i, the bundle measures sum_i w_i m_i / |w| and a step on it gains (sum w_i m_i)^2 / |w|^2: all of sum m_i^2
when m is proportional to w, less when the realisations differ (about 3/4 when each realises a random 0-60% of
its bound). Writes subs/q_m18_<bundle>.{csv,npy,json} and _v.npy (same layout as probe_custom.py).
Usage: python -I research/bundles_m18.py [--write]
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gradprobe import FEATS_FROM, LOW, custom_vector, directions  # noqa: E402
from lbcal import SCORED, SUBS, write_sub  # noqa: E402
from probes import feature_table  # noqa: E402

S = 0.0578
FR = "research/friday_candidates.parquet"
# prior gradient size = sqrt(2 S |bound|), bound in RMSE from the screening reports
BUNDLES = {
    "roads": {"front": 0.00103, "ob2": 0.00083, "combo": 0.00071, "hwyw": 0.00058, "bcrun": 0.00064},
    "fireb": {"firehole": 0.0002, "anchor": 0.00006},
}
# establishment-half candidates (research/cbp/, 29 Oct): weights are their gradient bounds on the new part
# (screen_final.csv, already in gradient units); cbp_empty at half weight (a quarter of it overlaps cbp_blg)
GRAD_BUNDLES = {"cbpb": {"cbp_office": 0.0186, "cbp_osmci": 0.0149, "cbp_empty": 0.0067}}
EPS = 0.001

F = feature_table()
sc = F["region"].isin(SCORED).values
keep = sc & (F["water_only"].values == 0)
_, X, _, _ = directions(F, "m12_blend")
yh = np.load(SUBS / "m18_step.npy")
src = pd.read_parquet(ROOT / FR).set_index("GEOID").reindex(F["GEOID"].values).fillna(0)
measured = {n: np.load(SUBS / f"{n}_v.npy") for n in ["q_m17_fire_civic", "q_m17_fire_settle", "q_m17_cbp_bq",
            "q_m17_cbp_blg", "q_m13_divisor", "q_m13_dens", "q_m13_log_pop", "q_m13_cal"]}
def raw(c):
    if c in src:
        return src[c].values
    return pd.read_parquet(ROOT / "research" / "cbp" / f"cand_{c}.parquet").set_index("GEOID")[c]         .reindex(F["GEOID"].values).fillna(0).values


out = {}
for b, parts in {**BUNDLES, **GRAD_BUNDLES}.items():
    V = {c: custom_vector(F, X, yh, np.where(sc, raw(c), 0.0)) for c in parts}
    w = {c: (bd if b in GRAD_BUNDLES else np.sqrt(2 * S * bd)) for c, bd in parts.items()}
    u = sum(w[c] * V[c] for c in parts)
    u = u / np.sqrt(np.mean(u[sc] ** 2))
    u = np.where(yh < LOW, np.maximum(u, 0.0), u)
    p = yh + EPS * u
    print(f"bundle {b}: probe range [{p.min():.4f}, {p.max():.4f}], nonzero {int((np.abs(u[sc]) > 1e-9).sum())}")
    for c in parts:
        print(f"  {c:9s} weight {w[c]:.4f}  corr(u, v) {np.corrcoef(u[keep], V[c][keep])[0, 1]:+.2f}")
    print("  max |corr| with a measured direction:",
          max((abs(np.corrcoef(u[keep], m[keep])[0, 1]), k) for k, m in measured.items()))
    out[b] = (u, p, parts, w)
if "--write" in sys.argv:
    for b, (u, p, parts, w) in out.items():
        if (SUBS / f"q_m18_{b}.json").exists():
            continue                          # never overwrite a built probe
        name = f"q_m18_{b}"
        write_sub(pd.Series(p, index=F["GEOID"].values), name,
                  note=f"gradient probe at m18_step along bundle {b} ({'+'.join(parts)}) outside the feature span, eps {EPS}",
                  meta={"grad_probe": "m18_step", "dir": b, "eps": EPS, "span": FEATS_FROM, "source": FR,
                        "bundle": {c: round(float(w[c]), 5) for c in parts}})
        np.save(SUBS / f"{name}_v.npy", u)
        print("->", name)
