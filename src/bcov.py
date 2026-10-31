"""Boundary-coverage reference (fixes divided-highway double counting of the outer-band approach).

The reference line of a boundary highway lies ON the tract boundary and is counted once in each neighbouring tract.
The band approach (routes4: Overture km 0-30 m outside) also picks up the far carriageway of a divided highway
(one-way share in the 1-30 m band 59-75% vs 31-52% inside tracts). Here we measure instead the length of the tract
BOUNDARY that runs along a signed road:
  cov_k  = length of boundary pieces within W m of signed roads with n_sig >= k (k = 1, 2, 3), keeping only
           connected pieces longer than MIN_PIECE m (drops the ~2W coverage of roads that merely cross the boundary)
  core   = sum(n_sig * km) of signed roads inside the tract farther than W m from its boundary
Reference = core + cov_1 + cov_2 + cov_3  (concurrency: a stretch with 2 routes counts twice).
Usage: python src/bcov.py [region ...] -> features/<region>-bcov.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import DATA, OUT, REGIONS, ref, to5070  # noqa: E402
from routes2 import RT2_SQL  # noqa: E402
from routes4 import REAL  # noqa: E402

W = 15.0
MIN_PIECE = 60.0


def build(region: str) -> pd.DataFrame:
    t0 = time.time()
    con = duckdb.connect()
    try:
        con.sql("LOAD spatial;")
    except duckdb.Error:
        con.sql("INSTALL spatial; LOAD spatial;")
    ss = pd.read_csv(ref(region, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    tp = (DATA / "strata" / region / f"{region}-census-tracts.parquet").as_posix()
    con.sql(f"""CREATE TABLE tr AS SELECT GEOID, g, ST_Boundary(g) AS bnd, ST_Buffer(g, -{W}) AS core
                FROM (SELECT GEOID, {to5070()}::GEOMETRY AS g FROM '{tp}')""")
    con.sql(f"""
        CREATE TABLE rs AS
        SELECT greatest(1, len(list_distinct([coalesce(r.network, '') || '|' || coalesce(r.ref, '')
                                              for r in routes if {REAL}]))) AS n_sig,
               {to5070()}::GEOMETRY AS g
        FROM '{ref(region, 'overture-roads.parquet')}'
        WHERE len(coalesce(routes, [])) > 0 AND ({RT2_SQL}) = 'SIG2'
    """)
    core = con.sql("""
        SELECT t.GEOID, sum(s.n_sig * ST_Length(ST_Intersection(s.g, t.core))) / 1000.0 AS bc_core
        FROM rs s JOIN tr t ON ST_Intersects(s.g, t.core) GROUP BY t.GEOID""").df()
    print(f"  [{region}] core {time.time()-t0:.0f}s", flush=True)
    out = ss.merge(core, on="GEOID", how="left")
    for k in (1, 2, 3):
        cov = con.sql(f"""
            WITH near AS (
              SELECT t.GEOID, any_value(t.bnd) AS bnd, ST_Union_Agg(ST_Buffer(s.g, {W})) AS u
              FROM rs s JOIN tr t ON ST_DWithin(s.g, t.bnd, {W})
              WHERE s.n_sig >= {k}
              GROUP BY t.GEOID),
            pieces AS (
              SELECT GEOID, unnest(ST_Dump(ST_LineMerge(ST_Intersection(bnd, u)))).geom AS p FROM near)
            SELECT GEOID, coalesce(sum(ST_Length(p)) FILTER (WHERE ST_Length(p) >= {MIN_PIECE}), 0) / 1000.0 AS bc_cov{k}
            FROM pieces GROUP BY GEOID""").df()
        out = out.merge(cov, on="GEOID", how="left")
        print(f"  [{region}] cov{k} {time.time()-t0:.0f}s", flush=True)
    out = out.fillna(0)
    out.to_parquet(OUT / f"{region}-bcov.parquet", index=False)
    print(f"{region}: bcov done {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
