"""Per-tract coverage-hole and civic-anchor features from research/pois/cache (built by firegeo.py).

geo_feats(sx, sy) -> DataFrame (rows in sample-submission order, 9,794) for a given set of fire sites (EPSG:5070 m):
  far{k}_n     buildings in the tract more than k km from every site (k = 3, 5, 8)
  far{k}_sh    the same as a share of the tract's buildings
  far5_max     largest ~250 m building cell more than 5 km from every site
  bw_dkm       building-weighted mean distance to the nearest site (km)
  anc_{a}_far  civic anchors of type a in the tract more than 3 km from every site (a = po, th, any)
  anc_{a}_n    civic anchors of type a in the tract
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

CACHE = Path(__file__).resolve().parent / "cache"
_G = pd.read_parquet(CACHE / "firegeo_cells.parquet")
_G = _G[_G.tract >= 0].reset_index(drop=True)
_A = pd.read_parquet(CACHE / "firegeo_anchors.parquet")
_A = _A[_A.tract >= 0].reset_index(drop=True)
_S = pd.read_parquet(CACHE / "firegeo_sites.parquet")
NT = len(pd.read_parquet(CACHE / "firegeo_tracts.parquet"))
AGROUP = {"po": ("post_office",), "th": ("town_hall", "courthouse"),
          "any": ("post_office", "town_hall", "courthouse", "library", "police_department", "community_center")}


def sites(kind="cat"):
    s = _S if kind == "any" else _S[_S.kind == "cat"]
    return s.x.values, s.y.values


def geo_feats(sx, sy, far_anchor_km=3.0) -> pd.DataFrame:
    kt = cKDTree(np.c_[sx, sy])
    d = kt.query(_G[["x", "y"]].values)[0] / 1000.0
    n, t = _G.n.values.astype(float), _G.tract.values
    out = {"b_cells": np.bincount(t, weights=n, minlength=NT)}
    tot = np.clip(out["b_cells"], 1, None)
    for k in (3, 5, 8):
        out[f"far{k}_n"] = np.bincount(t, weights=n * (d > k), minlength=NT)
        out[f"far{k}_sh"] = out[f"far{k}_n"] / tot
    m = np.zeros(NT)
    np.maximum.at(m, t, n * (d > 5))
    out["far5_max"] = m
    out["bw_dkm"] = np.bincount(t, weights=n * d, minlength=NT) / tot
    da = kt.query(_A[["x", "y"]].values)[0] / 1000.0
    for g, cats in AGROUP.items():
        isg = _A.cat.isin(cats).values
        out[f"anc_{g}_n"] = np.bincount(_A.tract.values, weights=isg.astype(float), minlength=NT)
        out[f"anc_{g}_far"] = np.bincount(_A.tract.values, weights=(isg & (da > far_anchor_km)).astype(float), minlength=NT)
    return pd.DataFrame(out)
