"""Boundary sampling v2 (run-filtered). Per tract, every STEP m along each boundary part: the nearest Overture copy within
MAXD m in three groups (sig: signed I/US/state route any class; uns: highway-class with no signed route), its offset and
side (ex: <= EXACT m, in, out). Only runs of >= MINRUN consecutive covered points count (drops roads that merely cross
the boundary: a crossing covers ~2*MAXD/STEP points). Permitted data only (Overture roads + tract polygons):
reads data/strata/<region>/<region>-census-tracts.parquet and data/reference/<region>/<region>-overture-roads.parquet.
Usage: python -I src/new/boundary/sample2.py REGION [OUT_DIR]
  -> OUT_DIR/samp2_<region>.parquet (default features/new; km per tract by group x side x offset bin)
  runtime about 1.5 min for northern-ca (591 tracts); roughly proportional to the tract count
"""
import sys, time
from pathlib import Path
import duckdb, numpy as np, pandas as pd, shapely
from shapely import STRtree

ROOT = Path(__file__).resolve().parents[3]
BASE = (ROOT / "data").as_posix()
R = sys.argv[1]
OUT_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "features" / "new"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT = OUT_DIR.as_posix()
STEP, MAXD, EXACT, MINRUN = 20.0, 30.0, 0.01, 5
BINS = np.array([0, EXACT, 1, 5, 15, MAXD + 1e-6])
REAL = (r"(regexp_matches(r.network, '^US:(I|US)(:|$)') OR regexp_matches(r.network, '^US:[A-Z]{2}$')"
        r" OR regexp_matches(r.network, '^US:[A-Z]{2}:(Loop|Spur|Business|Toll|Beltway|Bypass|Alternate|Truck|Connector|Express|Turnpike)')"
        r" OR regexp_matches(r.network, '(NTTA|HCTRA|CTRMA)'))"
        r" AND NOT regexp_matches(r.network, '(Historic|Old|Scenic|Future|NHT|NHS)')")
t0 = time.time()
con = duckdb.connect(); con.sql("LOAD spatial; SET memory_limit='2000MB'; SET threads=3;")
X = "ST_Transform(geometry, 'EPSG:4326', 'EPSG:5070', always_xy := true)"
tr = con.sql(f"SELECT GEOID, ST_AsWKB({X}) AS w FROM '{BASE}/strata/{R}/{R}-census-tracts.parquet'").df()
seg = con.sql(f"""SELECT class IN ('motorway','trunk','primary','secondary') AS nm,
     len(list_distinct([coalesce(r.network, '') || '|' || coalesce(r.ref, '') for r in coalesce(routes, []) if {REAL}])) AS n_sig,
     ST_AsWKB({X}) AS w
   FROM '{BASE}/reference/{R}/{R}-overture-roads.parquet'
   WHERE class IN ('motorway','trunk','primary','secondary') OR len(coalesce(routes, [])) > 0""").df()
con.close()
TG = shapely.from_wkb([bytes(x) for x in tr["w"].values])
SG = shapely.from_wkb([bytes(x) for x in seg["w"].values])
nm = seg["nm"].values.astype(bool); ns = seg["n_sig"].fillna(0).values.astype(int)
groups = {"sig": ns > 0, "uns": nm & (ns == 0)}
trees = {k: (STRtree(SG[m]), np.flatnonzero(m)) for k, m in groups.items()}
print(R, "tracts", len(tr), {k: int(m.sum()) for k, m in groups.items()}, f"{time.time()-t0:.0f}s", flush=True)


def runs_keep(cov):
    """Boolean mask of covered points belonging to runs of >= MINRUN consecutive covered points."""
    keep = np.zeros(len(cov), bool)
    if not cov.any():
        return keep
    c = np.r_[False, cov, False].astype(int)
    st, en = np.flatnonzero(np.diff(c) == 1), np.flatnonzero(np.diff(c) == -1)
    for a, b in zip(st, en):
        if b - a >= MINRUN:
            keep[a:b] = True
    return keep


rows = []
for gid, g in zip(tr["GEOID"].values, TG):
    rec = {"GEOID": gid}
    parts = [p for p in shapely.get_parts(shapely.boundary(g)) if shapely.length(p) > STEP]
    for k, (tree, idx) in trees.items():
        acc = {}
        for p in parts:
            pts = shapely.line_interpolate_point(p, np.arange(STEP / 2, shapely.length(p), STEP))
            ip, it = tree.query_nearest(pts, max_distance=MAXD, return_distance=False, all_matches=False)
            if len(ip) == 0:
                continue
            cov = np.zeros(len(pts), bool); cov[ip] = True
            keep = runs_keep(cov)
            sel = keep[ip]
            if not sel.any():
                continue
            ip, it = ip[sel], it[sel]
            s = SG[idx[it]]
            q = shapely.line_interpolate_point(s, shapely.line_locate_point(s, pts[ip]))
            d = shapely.distance(pts[ip], q)
            inside = shapely.contains_xy(g, shapely.get_x(q), shapely.get_y(q))
            side = np.where(d <= EXACT, 0, np.where(inside, 1, 2))          # 0 ex, 1 in, 2 out
            b_ = np.clip(np.digitize(d, BINS) - 1, 0, len(BINS) - 2)
            w = np.maximum(ns[idx[it]], 1) if k == "sig" else np.ones(len(ip))
            lo = ~nm[idx[it]]
            code = side * (len(BINS) - 1) + b_
            nb = 3 * (len(BINS) - 1)
            cnt = np.bincount(code, minlength=nb) * STEP / 1000
            cw = np.bincount(code, weights=w, minlength=nb) * STEP / 1000
            cl = np.bincount(code, weights=lo.astype(float), minlength=nb) * STEP / 1000
            for ci in np.flatnonzero(cnt):
                sd, bi = divmod(ci, len(BINS) - 1)
                key = f"{k}_{['ex', 'in', 'out'][sd]}_{bi}"
                acc[key] = acc.get(key, 0) + cnt[ci]
                if k == "sig":
                    acc[key + "_conc"] = acc.get(key + "_conc", 0) + cw[ci]
                    acc[key + "_lo"] = acc.get(key + "_lo", 0) + cl[ci]
        rec.update(acc)
    rows.append(rec)
res = pd.DataFrame(rows).fillna(0)
res.to_parquet(f"{OUT}/samp2_{R}.parquet", index=False)
c = sorted(x for x in res.columns if x != "GEOID" and not x.endswith(("_conc", "_lo")))
print(R, f"{time.time()-t0:.0f}s (run-filtered km by group/side/bin):")
print(res[c].sum().round(1).to_string())
