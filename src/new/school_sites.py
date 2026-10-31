"""School sites (permitted Overture POIs + building grid + tract polygons only): the fire-site rule applied to schools.

A site is a town (address-locality centre, >= 10 POIs, compact) or a settlement (connected 250 m cells with >= 15
buildings, >= 150 buildings) with NO Overture place in the official school categories (nor a school-named place in any
category) within 3 km: a school almost surely exists there, so HIFLD lists one that Overture does not count -> school gap.
Per tract: expected school gap E[1 - s/(s + M)], s = listed school places in the tract, M ~ Poisson-binomial over the
tract's sites (town 0.6, settlement 0.3), times the composite weight of one school gap 0.5 / (1 + pi_fire) / (2 + D_conc).
Inputs: the per-region point tables written by src/new/fire_extract.py (pts_, bgrid_, tracts_ in FIRE_DIR).
Usage: python -I src/new/school_sites.py FIRE_DIR OUT_PARQUET     (about 20 s)
  e.g. python -I src/new/school_sites.py features/new/work/fire features/new/cand_school_sites.parquet
"""
import re
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data import load  # noqa: E402
from probes import feature_table  # noqa: E402

SCHOOL_CATS = {"elementary_school", "middle_school", "high_school", "school", "private_school", "public_school"}
SCH_NAME = re.compile(r"(elementary|middle school|high school|junior high|intermediate school|\bisd\b|\bk-?8\b|\bk-?12\b"
                      r"|charter school|primary school|\bacademy\b|\bschool\b)", re.I)
SCH_NOT = re.compile(r"(driving|beauty|barber|dance|music|swim|martial|karate|cosmetology|nursing|truck|flight|dog|cook"
                     r"|art school|tutor|preschool|pre-school|daycare|day care|montessori|sunday school|school bus"
                     r"|school supply|uniform)", re.I)
P_TYPE = {"town": 0.6, "settle": 0.3}


def exp_gap(f, ps):
    """E[1 - f / (f + M)], M = sum of independent Bernoulli(ps)."""
    dist = np.array([1.0])
    for p in ps:
        dist = np.convolve(dist, [1 - p, p])
    m = np.arange(len(dist))
    return float((dist * np.where(f + m > 0, 1 - f / np.maximum(f + m, 1e-9), 0.0)).sum())


def assign(x, y, tree, geoids):
    ip, it = tree.query(shapely.points(x, y), predicate="intersects")
    g = np.full(len(x), "", dtype=object)
    first = pd.Series(it, index=ip).groupby(level=0).first()
    g[first.index.values] = geoids[first.values]
    return g


def region_sites(fire_dir: str, R: str) -> pd.DataFrame:
    tr = pd.read_parquet(f"{fire_dir}/tracts_{R}.parquet")
    geoids = tr.GEOID.values
    tree = shapely.STRtree(shapely.from_wkb(tr.wkb.values))
    p = pd.read_parquet(f"{fire_dir}/pts_{R}.parquet", columns=["x", "y", "cat", "nm", "loc"]).rename(columns={"loc": "locality"})
    nm = p.nm.fillna("")
    listed = p.cat.isin(SCHOOL_CATS)
    named = (~listed) & nm.str.contains(SCH_NAME) & ~nm.str.contains(SCH_NOT)
    tE = cKDTree(p.loc[listed | named, ["x", "y"]].values)
    p["GEOID"] = assign(p.x.values, p.y.values, tree, geoids)
    s_cat = p[listed].groupby("GEOID").size()
    flags = []
    lp = p[p.locality.fillna("") != ""]
    gg = lp.groupby("locality")
    town = pd.DataFrame({"n": gg.size(), "x": gg.x.median(), "y": gg.y.median()})
    lp2 = lp.join(town[["x", "y"]], on="locality", rsuffix="_c")
    town["spread"] = (np.hypot(lp2.x - lp2.x_c, lp2.y - lp2.y_c) / 1000).groupby(lp2.locality).median()
    town = town[(town.n >= 10) & (town.spread < 4)]
    town["dE"] = tE.query(town[["x", "y"]].values)[0] / 1000
    t1 = town[town.dE > 3]
    flags.append(pd.DataFrame({"x": t1.x.values, "y": t1.y.values, "type": "town"}))
    bg = pd.read_parquet(f"{fire_dir}/bgrid_{R}.parquet")
    gx0, gy0 = bg.gx.min(), bg.gy.min()
    M = np.zeros((bg.gx.max() - gx0 + 1, bg.gy.max() - gy0 + 1), dtype=bool)
    dense = bg[bg.nb >= 15]
    M[dense.gx - gx0, dense.gy - gy0] = True
    lab, _ = ndimage.label(M, structure=np.ones((3, 3)))
    dense = dense.assign(lab=lab[dense.gx - gx0, dense.gy - gy0], cx=(dense.gx + 0.5) * 250, cy=(dense.gy + 0.5) * 250)
    sg = dense.groupby("lab")
    st = pd.DataFrame({"nb": sg.nb.sum(), "x": (dense.cx * dense.nb).groupby(dense.lab).sum() / sg.nb.sum(),
                       "y": (dense.cy * dense.nb).groupby(dense.lab).sum() / sg.nb.sum()})
    st = st[st.nb >= 150]
    st["dE"] = tE.query(st[["x", "y"]].values)[0] / 1000
    s1 = st[st.dE > 3]
    flags.append(pd.DataFrame({"x": s1.x.values, "y": s1.y.values, "type": "settle"}))
    fl = pd.concat(flags, ignore_index=True)
    pairs = cKDTree(fl[["x", "y"]].values).query_pairs(2000, output_type="ndarray")
    A = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(fl), len(fl)))
    fl["site"] = connected_components(A, directed=False)[1]
    fl["prio"] = fl["type"].map({"town": 0, "settle": 1})
    rep = fl.sort_values("prio").groupby("site").first()
    types = fl.groupby("site")["type"].agg(set)
    rep["p"] = types.map(lambda s: 1 - np.prod([1 - P_TYPE[t] for t in s]))
    rep["has_town"] = types.map(lambda s: "town" in s)
    rep["GEOID"] = assign(rep.x.values, rep.y.values, tree, geoids)
    rep = rep[rep.GEOID != ""]
    t = pd.DataFrame({"GEOID": geoids, "region": R})
    t["s_listed"] = t.GEOID.map(s_cat).fillna(0)
    grp = {k: d for k, d in rep.groupby("GEOID")}
    cols = {"school_gap": [], "school_gap_town": [], "school_gap_settle": []}
    for gid, f in zip(t.GEOID.values, t.s_listed.values):
        d = grp.get(gid)
        if d is None:
            for c in cols:
                cols[c].append(0.0)
            continue
        cols["school_gap"].append(exp_gap(f, d.p.values))
        cols["school_gap_town"].append(exp_gap(f, np.full(int(d.has_town.sum()), P_TYPE["town"])))
        cols["school_gap_settle"].append(exp_gap(f, np.full(int((~d.has_town).sum()), P_TYPE["settle"])))
    for c, v in cols.items():
        t[c] = v
    print(f"{R}: school places {int(listed.sum())} (+{int(named.sum())} school-named elsewhere); towns {len(town)}, without "
          f"school evidence within 3 km {len(t1)}; settlements {len(st)} -> {len(s1)}; tracts with a site "
          f"{int((t.school_gap > 0).sum())} (no listed school {int(((t.school_gap > 0) & (t.s_listed == 0)).sum())})", flush=True)
    return t


def main():
    fire_dir, out_path = sys.argv[1], sys.argv[2]
    out = pd.concat([region_sites(fire_dir, R) for R in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]],
                    ignore_index=True)
    F = feature_table()[["GEOID", "region", "D_conc", "fire_gap1b"]]
    d = load()[["GEOID", "f_cat"]]
    out = F.merge(out.drop(columns=["region"]), on="GEOID", how="left").merge(d, on="GEOID", how="left").fillna(0)
    pi_fire = np.where((out.f_cat > 0) | (out.fire_gap1b > 0), 1.0, 0.5)
    out["school_w"] = 0.5 / (1 + pi_fire) / (2 + out.D_conc)
    for c in ("school_gap", "school_gap_town", "school_gap_settle"):
        out[f"{c}_cw"] = out[c] * out.school_w
    keep = ["GEOID", "region", "school_gap", "school_gap_town", "school_gap_settle", "school_w",
            "school_gap_cw", "school_gap_town_cw", "school_gap_settle_cw"]
    out[keep].to_parquet(out_path, index=False)
    print(out.groupby("region")["school_gap_cw"].agg(["mean", lambda s: int((s > 0).sum())]).round(5))


if __name__ == "__main__":
    main()
