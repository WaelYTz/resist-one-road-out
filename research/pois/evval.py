"""Evidence-label validation (label-free; complements research/holdout.py).

Label: a tract with NO Overture fire_department place that holds strict evidence of a station filed elsewhere (a
fire-named place in another plausible category, a fire_department alternate, or a fire_station building). These are
real stations missing from the official category, the closest analog we have of HIFLD stations Overture misses.
Eligible: scored, non-water tracts with f_cat = 0. Baseline: log pop, log land area, rural, region dummies (same as
holdout.py). Reports AUC, CV log-likelihood gain (nats/tract) and Brier gain of baseline + candidate vs baseline,
and mse_hint = dbrier x 0.17^2 x eligible share (same convention as holdout.py).

Caveat: a candidate built FROM the evidence (e.g. distance to evidence sites) is circular here; only candidates that
ignore evidence sites are valid in this test.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research"))


def _cv(X, y, seed):
    ll, br = np.zeros(len(y)), np.zeros(len(y))
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(X, y):
        m = LogisticRegression(max_iter=3000, C=10.0).fit(X[tr], y[tr])
        p = np.clip(m.predict_proba(X[te])[:, 1], 1e-6, 1 - 1e-6)
        ll[te] = y[te] * np.log(p) + (1 - y[te]) * np.log(1 - p)
        br[te] = (p - y[te]) ** 2
    return ll.mean(), br.mean()


class EvVal:
    def __init__(self, C):
        D = C.D
        self.C = C
        self.el = C.sc & (C.F["water_only"].values == 0) & (D["f_cat"].values == 0)
        self.y = (((D["f_mis"] + D["f_mis_alt"] + D["bf_fire"]) > 0).values[self.el]).astype(int)
        B = np.c_[np.log1p(D["pop_total"].fillna(0).values), np.log1p(D["aland_km2"].fillna(0).clip(lower=0).values),
                  D["rural"].fillna(0).values]
        R = pd.get_dummies(D["region"]).values.astype(float)
        self.base = np.c_[B, R][self.el]

    def evaluate(self, cands: dict, seeds: int = 5) -> pd.DataFrame:
        rows = []
        for s in range(seeds):
            llb, brb = _cv(self.base, self.y, s)
            for n, z in cands.items():
                z = np.nan_to_num(np.asarray(z, float))[self.el]
                zz = (z - z.mean()) / (z.std() + 1e-12)
                llc, brc = _cv(np.c_[self.base, zz], self.y, s)
                rows.append(dict(cand=n, auc=roc_auc_score(self.y, z) if z.std() > 0 else np.nan,
                                 dll=llc - llb, dbrier=brb - brc))
        R = pd.DataFrame(rows).groupby("cand").agg(auc=("auc", "mean"), dll=("dll", "mean"), dll_sd=("dll", "std"),
                                                   dbrier=("dbrier", "mean"))
        share = self.el.sum() / self.C.sc.sum()
        R["mse_hint"] = R["dbrier"] * 0.17 ** 2 * share
        R.attrs["label_rate"] = self.y.mean()
        return R.sort_values("dll", ascending=False)
