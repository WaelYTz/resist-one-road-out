"""Expanded route classification (v3 = v2 minus Historic/Old/Scenic/Future/NHT/NHS-only, which become HIST) — new columns only; v1 features stay untouched.

v1 (features.py) filed state Loop/Spur/Toll/Business networks under 'BUS'/'TPK', which drops major
freeways (Phoenix Loop 101/202/303 = US:AZ:Loop; San Antonio Loop 410/1604 = US:TX:Loop; toll roads).
v2 categories:
  SIG2 : US:I*, US:US*, US:<ST>, US:<ST>:(Loop|Spur|Business|Toll|Beltway|Bypass|Alternate|Truck|Connector|Express),
         Texas Trunk System, NTTA/HCTRA/toll authorities, US:NHS*, US:I:Future
  FM   : US:TX:(FM|RM|PR|RE|NASA)
  CTY  : US:<ST>:<County name> and US:CA:CR (county roads), US:BIA
  OTH2 : any other route (scenic, historic, national forest, NHT, bike, ...)
Per tract: km inside (clipped), km in the 1-30 m outer band, km in the <=1 m on-band, split by Overture class group.
Usage: python src/routes2.py [region ...] -> features/<region>-routes2.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import DATA, NAMED, OUT, REGIONS, ref, to5070  # noqa: E402

RT2_SQL = r"""
CASE
 WHEN list_bool_or([(regexp_matches(r.network, '^US:(I|US)(:|$)') OR regexp_matches(r.network, '^US:[A-Z]{2}$')
                    OR regexp_matches(r.network, '^US:[A-Z]{2}:(Loop|Spur|Business|Toll|Beltway|Bypass|Alternate|Truck|Connector|Express|Turnpike)')
                    OR regexp_matches(r.network, '(Texas Trunk System|NTTA|HCTRA|CTRMA|Toll)'))
                    AND NOT regexp_matches(r.network, '(Historic|Old|Scenic|Future|NHT|NHS)')
                    for r in coalesce(routes, [])]) THEN 'SIG2'
 WHEN list_bool_or([regexp_matches(r.network, '(Historic|Old|Scenic|Future|NHT|NHS)') for r in coalesce(routes, [])]) THEN 'HIST'
 WHEN list_bool_or([regexp_matches(r.network, '^US:TX:(FM|RM|PR|RE|NASA)') for r in coalesce(routes, [])]) THEN 'FM'
 WHEN list_bool_or([regexp_matches(r.network, '^US:[A-Z]{2}:[A-Z][a-z]') OR r.network IN ('US:CA:CR', 'US:BIA')
                    for r in coalesce(routes, [])]) THEN 'CTY'
 WHEN len(coalesce(routes, [])) > 0 THEN 'OTH2'
 ELSE 'NONE' END
"""

BANDS = {
    "in": None,
    "ob": "ST_Difference(ST_Buffer(g, 30.0), ST_Buffer(g, 1.0))",
    "on": "ST_Buffer(ST_Boundary(g), 1.0)",
}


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
        SELECT {RT2_SQL} AS rt2,
               CASE WHEN class IN {NAMED} THEN 'nm' WHEN class = 'tertiary' THEN 'te' ELSE 'lo' END AS cg,
               {to5070()}::GEOMETRY AS g
        FROM '{ref(region, 'overture-roads.parquet')}'
        WHERE len(coalesce(routes, [])) > 0
    """)
    out = ss.copy()
    for tag, expr in BANDS.items():
        if expr is None:
            con.sql("CREATE OR REPLACE TABLE band AS SELECT GEOID, g AS b FROM tr")
        else:
            con.sql(f"CREATE OR REPLACE TABLE band AS SELECT GEOID, {expr} AS b FROM tr")
        aggs = ", ".join(
            f"coalesce(sum(km) FILTER (WHERE rt2 = '{r}' AND cg = '{c}'), 0) AS r2_{tag}_{r}_{c}"
            for r in ["SIG2", "HIST", "FM", "CTY", "OTH2"] for c in ["nm", "te", "lo"])
        df = con.sql(f"""
            WITH x AS (
              SELECT b.GEOID, s.rt2, s.cg, ST_Length(ST_Intersection(s.g, b.b)) / 1000.0 AS km
              FROM rs s JOIN band b ON ST_Intersects(s.g, b.b))
            SELECT GEOID, {aggs} FROM x GROUP BY GEOID
        """).df()
        out = out.merge(df, on="GEOID", how="left")
        print(f"  [{region}] routes2 {tag} {time.time()-t0:.0f}s", flush=True)
    out = out.fillna(0)
    out.to_parquet(OUT / f"{region}-routes3.parquet", index=False)
    print(f"{region}: routes3 done {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
