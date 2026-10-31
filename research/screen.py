"""Shared offline screen for big-jump candidates (no submission, no labels).

    import sys; sys.path.insert(0, "research"); from screen import ctx, screen
    C = ctx()                       # feature table F, raw per-tract table D (same row order), m14 predictions, masks
    z = ...                         # candidate per-tract vector, aligned with C.F (9,794 rows, sample-submission order)
    print(screen(C, z, "my_candidate", r_hyp=None))

What screen() reports, over the 9,379 scored tracts (eastern-wa excluded):
  n_nonzero      tracts where z != 0
  orth_share     share of var(z) OUTSIDE the m11 feature span (the 28 terms every model since m11 uses). A probe can
                 only find new signal in that part; < 0.1 means the model can already express the candidate.
  m14_mean_nz    m14's mean prediction where z != 0
  If r_hyp is given (a hypothesised residual vector y_true - m14 under your mechanism, e.g. +0.25 on the tracts you
  believe are spikes and 0 elsewhere), it also reports
  gain_mse       public MSE gain of an optimal step along the out-of-span part of z: mean(v r)^2 / mean(v^2)
  gain_rmse      the same in RMSE at m14's 0.058143 (1st place needs about -0.0035; -0.0005 counts as a big jump)
Treat gain_* as an upper bound: it assumes the mechanism is exactly right.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path
from types import SimpleNamespace

import numpy as np

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

S14 = 0.05814334


def ctx():
    import gradprobe as gp
    from data import load
    from lbcal import SCORED
    from probes import feature_table
    F = feature_table()
    D = load().set_index("GEOID").reindex(F["GEOID"].values).reset_index()
    _, X, _, _ = gp.directions(F, "m12_blend")
    yh = np.load(ROOT / "subs" / "m14_grad.npy")
    sc = F["region"].isin(SCORED).values
    keep = sc & (F["water_only"].values == 0)
    return SimpleNamespace(F=F, D=D, X=X, yh=yh, sc=sc, keep=keep)


def screen(C, z, name="candidate", r_hyp=None) -> dict:
    z = np.nan_to_num(np.asarray(z, float))
    k = C.keep
    beta = np.linalg.lstsq(C.X[k], z[k], rcond=None)[0]
    zp = np.where(C.F["water_only"].values > 0, 0.0, z - C.X @ beta)
    out = dict(name=name, n_nonzero=int((z[C.sc] != 0).sum()),
               orth_share=float(np.var(zp[k]) / max(np.var(z[k]), 1e-18)),
               m14_mean_nz=float(C.yh[C.sc & (z != 0)].mean()) if (z[C.sc] != 0).any() else np.nan)
    if r_hyp is not None:
        r = np.asarray(r_hyp, float)
        g = np.mean(zp[C.sc] * r[C.sc]) ** 2 / max(np.mean(zp[C.sc] ** 2), 1e-18)
        out.update(gain_mse=float(g), gain_rmse=float(np.sqrt(max(S14 ** 2 - g, 0)) - S14))
    return {a: (round(b, 6) if isinstance(b, float) else b) for a, b in out.items()}


if __name__ == "__main__":
    C = ctx()
    for f in ("fire_ev_gap", "T_bc", "fire_far_pop", "estab_c30"):
        print(screen(C, C.F[f].values, f))
