"""Route-concurrency weighted signed km (hypothesis: the reference counts a concurrent stretch once per route).

For every Overture segment carrying v3 signed routes (routes2.RT2_SQL = 'SIG2'), n_sig = number of distinct
(network, ref) pairs among its real route systems (I / US / state / state Loop-Spur-Business-Toll... / toll
authorities; overlay networks such as NHS, STRAHNET, Texas Trunk System and historic/scenic routes are not counted).
Per tract and band (in / ob / on as in routes2.py, plus oo = 0-1 m outside the tract):
  r4_{band}_km : signed km               r4_{band}_conc : sum(km * n_sig)          r4_{band}_n2 : km with n_sig >= 2
  r4_{band}_div  : signed km on one-way (divided) carriageways
Usage: python src/routes4.py [region ...] -> features/<region>-routes4.parquet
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

REAL = (r"(regexp_matches(r.network, '^US:(I|US)(:|$)') OR regexp_matches(r.network, '^US:[A-Z]{2}$')"
        r" OR regexp_matches(r.network, '^US:[A-Z]{2}:(Loop|Spur|Business|Toll|Beltway|Bypass|Alternate|Truck|Connector|Express|Turnpike)')"
        r" OR regexp_matches(r.network, '(NTTA|HCTRA|CTRMA)'))"
        r" AND NOT regexp_matches(r.network, '(Historic|Old|Scenic|Future|NHT|NHS)')")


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
               list_bool_or([coalesce(a.access_type = 'denied' AND a."when".heading IS NOT NULL, false)
                             for a in coalesce(access_restrictions, [])]) AS oneway,
               {to5070()}::GEOMETRY AS g
        FROM '{ref(region, 'overture-roads.parquet')}'
        WHERE len(coalesce(routes, [])) > 0 AND ({RT2_SQL}) = 'SIG2'
    """)
    out = ss.copy()
    for tag, expr in {**BANDS, "oo": "ST_Difference(ST_Buffer(g, 1.0), g)"}.items():
        if expr is None:
            con.sql("CREATE OR REPLACE TABLE band AS SELECT GEOID, g AS b FROM tr")
        else:
            con.sql(f"CREATE OR REPLACE TABLE band AS SELECT GEOID, {expr} AS b FROM tr")
        df = con.sql(f"""
            WITH x AS (
              SELECT b.GEOID, s.n_sig, coalesce(s.oneway, false) AS oneway,
                     ST_Length(ST_Intersection(s.g, b.b)) / 1000.0 AS km
              FROM rs s JOIN band b ON ST_Intersects(s.g, b.b))
            SELECT GEOID, sum(km) AS r4_{tag}_km,
                   sum(km * n_sig) AS r4_{tag}_conc,
                   coalesce(sum(km) FILTER (WHERE n_sig >= 2), 0) AS r4_{tag}_n2,
                   coalesce(sum(km) FILTER (WHERE oneway), 0) AS r4_{tag}_div
            FROM x GROUP BY GEOID
        """).df()
        out = out.merge(df, on="GEOID", how="left")
        print(f"  [{region}] routes4 {tag} {time.time()-t0:.0f}s", flush=True)
    out = out.fillna(0)
    out.to_parquet(OUT / f"{region}-routes4.parquet", index=False)
    print(f"{region}: routes4 done {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
