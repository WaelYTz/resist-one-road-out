"""Boundary-band road features (permitted data only: Overture roads + tract polygons).

Rationale: a reference highway lying ON a tract boundary is counted (by polygon clipping) in BOTH
neighbouring tracts, while an Overture copy offset by a few metres is counted in only one of them.
So per tract we measure highway-ish Overture length
  on   : within 1 m of the boundary (coincident with the boundary -> counted on both sides)
  ob   : 1-30 m OUTSIDE the tract      (likely boundary road, Overture copy on neighbour side)
  ib   : 1-30 m INSIDE the tract
  ob2  : 30-80 m outside (control: parallel roads that are probably not the boundary)
by road group: nm (motorway/trunk/primary/secondary), sig (Interstate/US/State route), te (tertiary),
lowroute (any route in a class below secondary).

Usage: python src/bands.py [region ...] -> features/<region>-bands.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import NAMED, REGIONS, ROUTE_TYPE_SQL, ref, to5070, DATA, OUT  # noqa: E402

BANDS = {
    "on": "ST_Buffer(ST_Boundary(g), 1.0)",
    "ob": "ST_Difference(ST_Buffer(g, 30.0), ST_Buffer(g, 1.0))",
    "ib": "ST_Difference(ST_Buffer(g, -1.0), ST_Buffer(g, -30.0))",
    "ob2": "ST_Difference(ST_Buffer(g, 80.0), ST_Buffer(g, 30.0))",
}


def build(region: str) -> pd.DataFrame:
    t0 = time.time()
    con = duckdb.connect()
    try:
        con.sql("LOAD spatial;")
    except duckdb.Error:
        con.sql("INSTALL spatial; LOAD spatial;")
    ss = pd.read_csv(ref(region, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    tracts_path = (DATA / "strata" / region / f"{region}-census-tracts.parquet").as_posix()
    con.sql(f"CREATE TABLE tr AS SELECT GEOID, {to5070()}::GEOMETRY AS g FROM '{tracts_path}'")
    con.sql(f"""
        CREATE TABLE hs AS
        SELECT CASE WHEN class IN {NAMED} THEN 1 ELSE 0 END AS is_nm,
               CASE WHEN class = 'tertiary' THEN 1 ELSE 0 END AS is_te,
               {ROUTE_TYPE_SQL} AS rt,
               {to5070()}::GEOMETRY AS g
        FROM '{ref(region, 'overture-roads.parquet')}'
        WHERE class IN ('motorway','trunk','primary','secondary','tertiary') OR len(coalesce(routes, [])) > 0
    """)
    out = ss.copy()
    for tag, expr in BANDS.items():
        con.sql(f"CREATE OR REPLACE TABLE band AS SELECT GEOID, {expr} AS b FROM tr")
        df = con.sql(f"""
            WITH x AS (
              SELECT b.GEOID, s.is_nm, s.is_te, s.rt, ST_Length(ST_Intersection(s.g, b.b)) / 1000.0 AS km
              FROM hs s JOIN band b ON ST_Intersects(s.g, b.b)
            )
            SELECT GEOID,
              coalesce(sum(km) FILTER (WHERE is_nm = 1), 0) AS {tag}_nm,
              coalesce(sum(km) FILTER (WHERE rt IN ('I','US','ST')), 0) AS {tag}_sig,
              coalesce(sum(km) FILTER (WHERE rt IN ('I','US','ST') AND is_nm = 1), 0) AS {tag}_sig_nm,
              coalesce(sum(km) FILTER (WHERE is_nm = 1 AND rt = 'NONE'), 0) AS {tag}_nm_noroute,
              coalesce(sum(km) FILTER (WHERE is_te = 1), 0) AS {tag}_te,
              coalesce(sum(km) FILTER (WHERE is_nm = 0 AND rt <> 'NONE'), 0) AS {tag}_lowroute,
              coalesce(sum(km) FILTER (WHERE rt IN ('BUS','CTY','FM','TPK','OTH')), 0) AS {tag}_othroute
            FROM x GROUP BY GEOID
        """).df()
        out = out.merge(df, on="GEOID", how="left")
        print(f"  [{region}] band {tag} {time.time()-t0:.0f}s", flush=True)
    out = out.fillna(0)
    out.to_parquet(OUT / f"{region}-bands.parquet", index=False)
    print(f"{region}: bands done {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
