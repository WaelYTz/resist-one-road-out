"""Fire-station coverage geometry per tract (permitted data only: Overture places + buildings, tract polygons, strata).

Builds research/pois/cache/firegeo.parquet (rows in sample-submission order, all 5 regions):
  * fire sites: Overture places with categories.primary = fire_department ("cat");
    evidence sites: fire-named places filed elsewhere (pois2.FIRE_STRICT in FIRE_CATS, or fire_department alternate),
    Overture buildings with class fire_station or a fire-station name ("ev").
  * building grid: Overture building centroids (bbox centre) counted in 0.0025 deg cells (~250 m), cell -> tract by
    point in polygon, distance from each cell to the nearest cat site and the nearest cat+ev site.
  * civic anchors: post_office, town_hall, courthouse, library, police_department, community_center places, with the
    distance to the nearest cat / cat+ev fire site.
Usage: python research/pois/firegeo.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from features import DATA, REGIONS, ref, to5070  # noqa: E402
from pois2 import FIRE_CATS, FIRE_NOT, FIRE_STRICT  # noqa: E402

OUT = Path(__file__).resolve().parent / "cache"
CELL = 0.0025
ANCHORS = ("post_office", "town_hall", "courthouse", "library", "police_department", "community_center")


def build():
    OUT.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.sql("LOAD spatial;")
    T, S, G, A = [], [], [], []
    for r in REGIONS:
        t0 = time.time()
        order = pd.read_csv(ref(r, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
        tp = (DATA / "strata" / r / f"{r}-census-tracts.parquet").as_posix()
        t = con.sql(f"SELECT GEOID, ST_AsWKB({to5070()}::GEOMETRY) AS wkb FROM '{tp}'").df()
        t = order.merge(t, on="GEOID", how="left")
        t["region"] = r
        T.append(t)
        pois = ref(r, "overture-pois.parquet")
        s = con.sql(f"""
            WITH p AS (SELECT {to5070()}::GEOMETRY AS g, coalesce(categories."primary", '') AS cat,
                              coalesce(categories.alternate, []) AS alt, lower(coalesce(names."primary", '')) AS nm
                       FROM '{pois}')
            SELECT ST_X(g) x, ST_Y(g) y,
                   CASE WHEN cat = 'fire_department' THEN 'cat' ELSE 'ev' END AS kind
            FROM p
            WHERE cat = 'fire_department'
               OR (cat IN {FIRE_CATS} AND regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}'))
               OR (list_contains(alt, 'fire_department') AND regexp_matches(nm, '{FIRE_STRICT}'))
        """).df()
        sb = con.sql(f"""
            SELECT ST_X(c) x, ST_Y(c) y, 'ev' AS kind FROM (
              SELECT ST_Transform(ST_Centroid(geometry::GEOMETRY), 'EPSG:4326', 'EPSG:5070', always_xy := true) AS c,
                     class, lower(coalesce(names."primary", '')) AS nm
              FROM '{ref(r, 'overture-buildings.parquet')}'
              WHERE class = 'fire_station' OR names."primary" IS NOT NULL)
            WHERE class = 'fire_station' OR (regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}'))
        """).df()
        s = pd.concat([s, sb], ignore_index=True)
        s["region"] = r
        S.append(s)
        a = con.sql(f"""
            SELECT ST_X(g) x, ST_Y(g) y, cat FROM (
              SELECT {to5070()}::GEOMETRY AS g, categories."primary" AS cat FROM '{pois}'
              WHERE categories."primary" IN {ANCHORS})
        """).df()
        a["region"] = r
        A.append(a)
        g = con.sql(f"""
            WITH c AS (
              SELECT floor((bbox.xmin + bbox.xmax) / 2 / {CELL})::BIGINT AS gx,
                     floor((bbox.ymin + bbox.ymax) / 2 / {CELL})::BIGINT AS gy, count(*) AS n
              FROM '{ref(r, 'overture-buildings.parquet')}' GROUP BY 1, 2)
            SELECT n, ST_X(q) x, ST_Y(q) y FROM (
              SELECT n, ST_Transform(ST_Point((gx + 0.5) * {CELL}, (gy + 0.5) * {CELL}), 'EPSG:4326', 'EPSG:5070',
                                     always_xy := true) AS q FROM c)
        """).df()
        g["region"] = r
        G.append(g)
        print(f"{r}: {len(s)} fire sites ({(s.kind == 'cat').sum()} cat), {len(a)} anchors, {len(g)} cells, "
              f"{g.n.sum()} buildings, {time.time() - t0:.0f}s", flush=True)
    T = pd.concat(T, ignore_index=True)
    S = pd.concat(S, ignore_index=True)
    A = pd.concat(A, ignore_index=True)
    G = pd.concat(G, ignore_index=True)
    polys = shapely.from_wkb([bytes(b) if b is not None else None for b in T["wkb"].values])
    tree = shapely.STRtree(polys)

    def tract_of(x, y):
        pi, ti = tree.query(shapely.points(x, y), predicate="intersects")
        out = np.full(len(x), -1)
        out[pi] = ti
        return out

    G["tract"] = tract_of(G.x.values, G.y.values)
    A["tract"] = tract_of(A.x.values, A.y.values)
    S["tract"] = tract_of(S.x.values, S.y.values)
    kc = cKDTree(S.loc[S.kind == "cat", ["x", "y"]].values)
    ka = cKDTree(S[["x", "y"]].values)
    for D, nm in ((G, "cells"), (A, "anchors")):
        D["d_cat"] = kc.query(D[["x", "y"]].values)[0] / 1000.0
        D["d_any"] = ka.query(D[["x", "y"]].values)[0] / 1000.0
    G.to_parquet(OUT / "firegeo_cells.parquet", index=False)
    A.to_parquet(OUT / "firegeo_anchors.parquet", index=False)
    S.to_parquet(OUT / "firegeo_sites.parquet", index=False)
    T.drop(columns="wkb").to_parquet(OUT / "firegeo_tracts.parquet", index=False)
    print("cells", len(G), "anchors", len(A), "sites", len(S), flush=True)


if __name__ == "__main__":
    build()
