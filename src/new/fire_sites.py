"""Unlisted-fire-station sites (permitted Overture data + tract polygons only) and the expected fire gap they imply.

A site is a place where a real station very likely exists but Overture shows no fire evidence (listed fire_department
place, misfiled fire-named place or fire_station building) within a few km:
  town  : address-locality centre (>= 10 POIs, compact) with no fire place carrying its name and none within 3 km
  anchor: post office / town or city hall / courthouse / library / police with no fire evidence within 5 km
  settle: settlement (connected 250 m cells with >= 15 buildings, >= 150 buildings) with no fire evidence within 3 km
Flags within 2 km merge into one site; P(real unlisted station) = 1 - prod(1 - p_type) over the types present.
Per tract: expected fire gap E[1 - f/(f + M)], f = listed fire places in the tract, M = Poisson-binomial count of
the tract's sites. Writes one row per tract (GEOID, region, f_listed, unl_gap, unl_pany, unl_gap_town, unl_gap_anchor,
unl_gap_settle, unl_gap_civic, unl_nsites) to OUT_PARQUET (default features/new/fire_sites_all.parquet).
Inputs: the per-region tables written by src/new/fire_extract.py in WORK_DIR (default features/new/work/fire).
Usage: python -I src/new/fire_sites.py [WORK_DIR] [OUT_PARQUET]     (about 20 s)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from pois2 import FIRE_NOT, FIRE_STRICT  # noqa: E402

OUT = str(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "features" / "new" / "work" / "fire")
OUT_PARQUET = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "features" / "new" / "fire_sites_all.parquet"
REGIONS = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]
ANCHOR_CATS = {"post_office", "town_hall", "courthouse", "library", "public_library", "police_department"}
CITYHALL_RX = r"(?:city hall|town hall|town of |city of |municipal (?:building|complex|center)|village of )"
EXTRA_CATS = {"", "health_and_medical", "professional_services", "organization", "printing_services",
              "real_estate_service", "armed_forces_branch", "physical_therapy", "construction_services",
              "home_security", "gas_station"}
P_TYPE = {"town": 0.6, "anchor": 0.4, "settle": 0.3}


def nc(rx: str) -> str:
    """Make every group non-capturing (pandas str.contains warns on capture groups)."""
    return rx.replace("(?:", "(").replace("(", "(?:")


def assign(px, py, tree, geoids):
    ip, it = tree.query(shapely.points(px, py), predicate="intersects")
    g = np.full(len(px), "", dtype=object)
    first = pd.Series(it, index=ip).groupby(level=0).first()
    g[first.index.values] = geoids[first.values]
    return g


def exp_gap(f, ps):
    """E[1 - f / (f + M)] and P(M >= 1), M = sum of independent Bernoulli(ps)."""
    dist = np.array([1.0])
    for p in ps:
        dist = np.convolve(dist, [1 - p, p])
    m = np.arange(len(dist))
    g = np.where(f + m > 0, 1 - f / np.maximum(f + m, 1e-9), 0.0)
    return float((dist * g).sum()), float(1 - dist[0])


rows = []
for R in REGIONS:
    tr = pd.read_parquet(f"{OUT}/tracts_{R}.parquet")
    geoids = tr.GEOID.values
    tree = shapely.STRtree(shapely.from_wkb(tr.wkb.values))
    p = pd.read_parquet(f"{OUT}/pts_{R}.parquet").rename(columns={"loc": "locality"})
    fb = pd.read_parquet(f"{OUT}/fbld_{R}.parquet")
    p["fire_x"] = ((~p.fire_listed) & (~p.fire_mis) & p.cat.isin(EXTRA_CATS)
                   & p.nm.str.contains(nc(FIRE_STRICT), regex=True) & ~p.nm.str.contains(nc(FIRE_NOT), regex=True))
    E = pd.concat([p.loc[p.fire_listed | p.fire_mis | p.fire_x, ["x", "y"]], fb[["x", "y"]]], ignore_index=True)
    tE = cKDTree(E.values)
    p["GEOID"] = assign(p.x.values, p.y.values, tree, geoids)
    f_cat = p[p.fire_listed].groupby("GEOID").size()
    flags = []
    # towns
    lp = p[p.locality != ""]
    g = lp.groupby("locality")
    town = pd.DataFrame({"n": g.size(), "x": g.x.median(), "y": g.y.median(), "listed": g.fire_listed.sum()})
    lp2 = lp.join(town[["x", "y"]], on="locality", rsuffix="_c")
    town["spread"] = (np.hypot(lp2.x - lp2.x_c, lp2.y - lp2.y_c) / 1000).groupby(lp2.locality).median()
    town = town[(town.n >= 10) & (town.spread < 4)]
    town["dE"] = tE.query(town[["x", "y"]].values)[0] / 1000
    t1 = town[(town.listed == 0) & (town.dE > 3)]
    flags.append(pd.DataFrame({"x": t1.x.values, "y": t1.y.values, "type": "town"}))
    # civic anchors
    anc = p[p.cat.isin(ANCHOR_CATS) | (p.cat.isin(["central_government_office", "public_service_and_government"])
                                       & p.nm.str.contains(CITYHALL_RX, regex=True))]
    da = tE.query(anc[["x", "y"]].values)[0] / 1000
    a1 = anc[da > 5]
    flags.append(pd.DataFrame({"x": a1.x.values, "y": a1.y.values, "type": "anchor"}))
    # settlements
    bg = pd.read_parquet(f"{OUT}/bgrid_{R}.parquet")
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
    # merge flags within 2 km into sites
    pairs = cKDTree(fl[["x", "y"]].values).query_pairs(2000, output_type="ndarray")
    A = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(fl), len(fl)))
    _, comp = connected_components(A, directed=False)
    fl["site"] = comp
    fl["prio"] = fl["type"].map({"town": 0, "anchor": 1, "settle": 2})
    rep = fl.sort_values("prio").groupby("site").first()       # site location: town > anchor > settlement
    types = fl.groupby("site")["type"].agg(lambda s: set(s))
    # fixed type order (a set's iteration order changes with the string hash seed, which moves 3-type sites by 1 ulp)
    rep["p"] = types.map(lambda s: 1 - np.prod([1 - P_TYPE[t] for t in P_TYPE if t in s]))
    for k in ("town", "anchor", "settle"):
        rep[f"has_{k}"] = types.map(lambda s, k=k: k in s)
    rep["GEOID"] = assign(rep.x.values, rep.y.values, tree, geoids)
    rep = rep[rep.GEOID != ""]
    t = pd.DataFrame({"GEOID": geoids, "region": R})
    t["f_listed"] = t.GEOID.map(f_cat).fillna(0)
    grp = {gid: d for gid, d in rep.groupby("GEOID")}
    cols = {c: [] for c in ("unl_gap", "unl_pany", "unl_gap_town", "unl_gap_anchor", "unl_gap_settle", "unl_gap_civic")}
    for gid, f in zip(t.GEOID.values, t.f_listed.values):
        d = grp.get(gid)
        if d is None:
            for c in cols:
                cols[c].append(0.0)
            continue
        e, pa = exp_gap(f, d.p.values)
        cols["unl_gap"].append(e)
        cols["unl_pany"].append(pa)
        civ = d[d.has_town | d.has_anchor]                         # towns and civic anchors only (no suburbs)
        pc = 1 - (1 - P_TYPE["town"] * civ.has_town) * (1 - P_TYPE["anchor"] * civ.has_anchor)
        cols["unl_gap_civic"].append(exp_gap(f, pc.values.astype(float))[0])
        for k in ("town", "anchor", "settle"):                    # single-mechanism versions
            cols[f"unl_gap_{k}"].append(exp_gap(f, np.full(int(d[f"has_{k}"].sum()), P_TYPE[k]))[0])
    for c, v in cols.items():
        t[c] = v
    t["unl_nsites"] = t.GEOID.map(rep.groupby("GEOID").size()).fillna(0)
    rows.append(t)
    print(f"{R}: flags town {int((fl.type == 'town').sum())} anchor {int((fl.type == 'anchor').sum())} settle "
          f"{int((fl.type == 'settle').sum())} -> sites {fl.site.nunique()} ({len(rep)} in tracts); tracts with a site "
          f"{int((t.unl_nsites > 0).sum())}, of which f_listed = 0: {int(((t.unl_nsites > 0) & (t.f_listed == 0)).sum())}",
          flush=True)
out = pd.concat(rows, ignore_index=True)
OUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)
out.to_parquet(OUT_PARQUET, index=False)
print(out.describe().T[["mean", "max"]].round(4).to_string())
