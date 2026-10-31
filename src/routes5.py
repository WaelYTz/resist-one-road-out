"""Local-name duplicates (hypothesis: TIGER carries one coincident record per NAME on an edge, routes and local names).

TIGER/Line road files "contain multiple overlapping road segments", one per feature name (2024 TechDoc 4.12.4),
and every record of an edge carries the edge's MTFCC. A signed highway through a town is therefore stored as
"State Hwy 51" AND "N Main St", both S1200. routes4 counts route numbers only; here a signed segment whose Overture
`names.primary` is a local street name (not a route designation) gets one extra copy:
  n_dup = n_sig + 1[local name]
Per tract and band (in / ob / oo as in routes4): r5_{band}_dup = sum(km * n_dup), r5_{band}_loc = km with a local name.
Usage: python src/routes5.py [region ...] -> features/<region>-routes5.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import DATA, OUT, REGIONS, ref, to5070  # noqa: E402
from routes2 import BANDS, RT2_SQL  # noqa: E402
from routes4 import REAL  # noqa: E402

ROUTE_LIKE = (r"(?i)(^|\b)(interstate|i-? ?\d|us(-| )?(hwy|highway|route|\d)|u\.s\.|state (hwy|highway|route|road|loop|spur)"
              r"|sh ?\d|sr ?\d|hwy|highway|route|loop \d|spur \d|farm[- ]to[- ]market|fm ?\d|turnpike|tollway|toll road"
              r"|freeway|expressway|business|bypass)")


def build(region: str) -> pd.DataFrame:
    t0 = time.time()
    con = duckdb.connect()
    try:
        con.sql("LOAD spatial;")
    except duckdb.Error:
        con.sql("INSTALL spatial; LOAD spatial;")
    ss = pd.read_csv(ref(region, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    tp = (DATA / "strata" / region / f"{region}-census-tracts.parquet").as_posix()
    con.sql(f"CREATE TABLE tr AS SELECT GEOID, {to5070()}::GEOMETRY AS g FROM '{tp}'")
    con.sql(f"""
        CREATE TABLE rs AS
        SELECT greatest(1, len(list_distinct([coalesce(r.network, '') || '|' || coalesce(r.ref, '')
                                              for r in routes if {REAL}]))) AS n_sig,
               (names."primary" IS NOT NULL AND NOT regexp_matches(names."primary", '{ROUTE_LIKE}'))::INT AS loc,
               {to5070()}::GEOMETRY AS g
        FROM '{ref(region, 'overture-roads.parquet')}'
        WHERE len(coalesce(routes, [])) > 0 AND ({RT2_SQL}) = 'SIG2'
    """)
    out = ss.copy()
    for tag, expr in {**{k: v for k, v in BANDS.items() if k != "on"}, "oo": "ST_Difference(ST_Buffer(g, 1.0), g)"}.items():
        if expr is None:
            con.sql("CREATE OR REPLACE TABLE band AS SELECT GEOID, g AS b FROM tr")
        else:
            con.sql(f"CREATE OR REPLACE TABLE band AS SELECT GEOID, {expr} AS b FROM tr")
        df = con.sql(f"""
            WITH x AS (
              SELECT b.GEOID, s.n_sig, s.loc, ST_Length(ST_Intersection(s.g, b.b)) / 1000.0 AS km
              FROM rs s JOIN band b ON ST_Intersects(s.g, b.b))
            SELECT GEOID, sum(km * (n_sig + loc)) AS r5_{tag}_dup, sum(km * loc) AS r5_{tag}_loc
            FROM x GROUP BY GEOID
        """).df()
        out = out.merge(df, on="GEOID", how="left")
        print(f"  [{region}] routes5 {tag} {time.time()-t0:.0f}s", flush=True)
    out = out.fillna(0)
    out.to_parquet(OUT / f"{region}-routes5.parquet", index=False)
    print(f"{region}: routes5 done {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
