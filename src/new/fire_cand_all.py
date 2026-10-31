"""Per-tract inputs of the fire candidates bld_far and town_farlisted_f0 (permitted Overture data + tract polygons only).

Reconstructed producer of cand_all.parquet, which src/new/fire_screen.py reads: the original script is not in the
repository. The definitions below were recovered from the saved candidates (features/new/cand_bld_far.parquet and
cand_town_farlisted_f0.parquet) and rebuild both: town_farlisted_f0 exactly, bld_far to 3e-16 (the order of DuckDB's
grouped grid rows changes the float sums; the submitted probe values are identical; see src/new/README.md):
  n_bld_grid     Overture buildings in the tract, summed over the 250 m cells of bgrid_<region> whose centre lies in
                 the tract (the building grid of fire_extract.py: one count per cell, from bbox centres)
  bld_dL_km      building-weighted mean, over those cells, of the distance (km) from the cell centre to the nearest
                 listed fire place (categories.primary = fire_department) in the region
  town_farlisted number of towns (the fire_sites.py rule: an address locality with >= 10 places and median spread
                 < 4 km, centred at the median position) whose centre lies in the tract, that have at least one listed
                 fire place carrying their locality name, but no listed fire place within 2 km of the centre
                 (the saved file fixes the cut between 1.99 and 2.05 km; 2 km is the round value in that interval)
fire_screen.py then forms bld_far = 1[f_cat = 0] * clip((bld_dL_km - 3) / 5, 0, 1) * 1[n_bld_grid >= 300] and
town_farlisted_f0 = 1[f_cat = 0] * 1[town_farlisted > 0].
Inputs: pts_, bgrid_ and tracts_<region>.parquet written by src/new/fire_extract.py in WORK_DIR.
Usage: python -I src/new/fire_cand_all.py [WORK_DIR] [OUT_PARQUET]     (15-35 s)
  defaults: WORK_DIR = features/new/work/fire, OUT_PARQUET = WORK_DIR/cand_all.parquet
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
REGIONS = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]
TOWN_LISTED_KM = 2.0


def assign(px, py, tree, geoids):
    """GEOID of the first tract polygon containing each point ("" if none), as in fire_sites.py."""
    ip, it = tree.query(shapely.points(px, py), predicate="intersects")
    g = np.full(len(px), "", dtype=object)
    first = pd.Series(it, index=ip).groupby(level=0).first()
    g[first.index.values] = geoids[first.values]
    return g


def region_table(work: Path, R: str) -> pd.DataFrame:
    tr = pd.read_parquet(work / f"tracts_{R}.parquet")
    geoids = tr.GEOID.values
    tree = shapely.STRtree(shapely.from_wkb(tr.wkb.values))
    p = pd.read_parquet(work / f"pts_{R}.parquet", columns=["x", "y", "loc", "fire_listed"]).rename(columns={"loc": "locality"})
    tL = cKDTree(p.loc[p.fire_listed, ["x", "y"]].values)
    # building grid: cells sorted so the per-tract sums do not depend on the row order DuckDB wrote
    bg = pd.read_parquet(work / f"bgrid_{R}.parquet").sort_values(["gx", "gy"], kind="mergesort")
    cx, cy = (bg.gx.values + 0.5) * 250, (bg.gy.values + 0.5) * 250
    cells = pd.DataFrame({"GEOID": assign(cx, cy, tree, geoids), "nb": bg.nb.values.astype(float),
                          "dL": tL.query(np.c_[cx, cy])[0] / 1000})
    cells = cells[cells.GEOID != ""]
    g = cells.groupby("GEOID")
    n_bld = g.nb.sum()
    d_bld = (cells.dL * cells.nb).groupby(cells.GEOID).sum() / n_bld
    # towns (same rule as fire_sites.py) with a listed fire place carrying their name, none within 2 km
    lp = p[p.locality != ""]
    gl = lp.groupby("locality")
    town = pd.DataFrame({"n": gl.size(), "x": gl.x.median(), "y": gl.y.median(), "listed": gl.fire_listed.sum()})
    lp2 = lp.join(town[["x", "y"]], on="locality", rsuffix="_c")
    town["spread"] = (np.hypot(lp2.x - lp2.x_c, lp2.y - lp2.y_c) / 1000).groupby(lp2.locality).median()
    town = town[(town.n >= 10) & (town.spread < 4)]
    town["dL"] = tL.query(town[["x", "y"]].values)[0] / 1000
    t1 = town[(town.listed > 0) & (town.dL > TOWN_LISTED_KM)]
    tg = pd.Series(assign(t1.x.values, t1.y.values, tree, geoids))
    n_town = tg[tg != ""].value_counts()
    t = pd.DataFrame({"GEOID": geoids, "region": R})
    t["bld_dL_km"] = t.GEOID.map(d_bld)
    t["n_bld_grid"] = t.GEOID.map(n_bld).fillna(0)
    t["town_farlisted"] = t.GEOID.map(n_town).fillna(0)
    print(f"{R}: tracts {len(t)}, with grid buildings {int((t.n_bld_grid > 0).sum())}; towns {len(town)}, "
          f"far-listed {len(t1)} -> tracts {int((t.town_farlisted > 0).sum())}", flush=True)
    return t


def main():
    work = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "features" / "new" / "work" / "fire"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else work / "cand_all.parquet"
    res = pd.concat([region_table(work, R) for R in REGIONS], ignore_index=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(out, index=False)
    print("->", out)


if __name__ == "__main__":
    main()
