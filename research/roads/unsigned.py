"""Unsigned highway-like Overture segments (no SIG2 route relation) per tract: idea (a) + frontage roads.

Categories (by names.primary, only segments whose routes[] carry no SIG2 network):
  cur    current state/US/interstate designation in the name: 'State Highway 82A', 'SH 9', 'US 69', 'Hwy 51',
         'Highway 6', 'OK-3', 'AZ 87', 'CA-49', 'TX 71', 'State Route 89', 'Loop 410', 'Spur 5', 'Interstate 20'
         (Old / Former / Historic / County / FM / RM / frontage / service / access / express-lane names excluded)
  front  freeway frontage / service roads: 'Frontage', 'Service Rd', 'Access Rd', 'Feeder', or a 'cur' name on a
         secondary/tertiary/lower segment lying within 120 m of a signed motorway/trunk (parallel frontage pattern)
  hwyw   '<Name> Highway' without a number (Carefree Highway, Garden Highway, Hunt Highway): county highways
  old    Old / Former highway names
Class groups: nm (motorway..secondary, counted in Overture's observed O) vs lo (tertiary and below, not in O).
Bands: in (clipped to tract), ob (0-30 m outside the tract: the boundary copy of a line ON the boundary).
Output: research/roads/unsigned.parquet with u_{cat}_{cg}_{band} km.
"""
import sys, time
from pathlib import Path
import duckdb, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from features import DATA, ref, to5070  # noqa
from routes2 import RT2_SQL  # noqa

DESIG = (r"(?i)(\bstate\s+(highway|hwy|route|rte|road|loop|spur)\s*\d|\bs\.?h\.?[\s-]*\d|\bsr[\s-]*\d|\bu\.?s\.?\s*(highway|hwy|route|rte)?[\s-]*\d"
         r"|\b(highway|hwy)[\s-]*\d|\binterstate[\s-]*\d|\bi[\s-]+\d|\bih[\s-]*\d|\b(ok|okla|az|ariz|ca|calif|tx|tex)[\s-]*\d|\b(loop|spur)\s+\d|\bbusiness\s+\d)")
EXCL = r"(?i)\b(old|former|historic|county|cr|co\.? rd|fm|rm|farm|ranch|frontage|service|svc|access|feeder|express lane|hov|ramp|exit|connector)\b"
FRONT = r"(?i)\b(frontage|service\s*(road|rd|drive|dr)|svc\s*rd|feeder)\b"
NOTFRONT = r"(?i)\b(forest|fs|nfs|usfs|national)\s+service\b"
HWYW = r"(?i)\b(highway|hwy)\b"
OLD = r"(?i)\b(old|former|historic)\b"

REG = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]
parts = []
for reg in REG:
    t0 = time.time()
    con = duckdb.connect(); con.sql("LOAD spatial")
    tp = (DATA / "strata" / reg / f"{reg}-census-tracts.parquet").as_posix()
    con.sql(f"CREATE TABLE tr AS SELECT GEOID, {to5070()}::GEOMETRY AS g FROM '{tp}'")
    con.sql(f"""CREATE TABLE s0 AS SELECT id, class, coalesce(names."primary", '') AS nm, ({RT2_SQL}) AS rt2,
                CASE WHEN class IN ('motorway','trunk','primary','secondary') THEN 'nm' ELSE 'lo' END AS cg,
                {to5070()}::GEOMETRY AS g FROM '{ref(reg, 'overture-roads.parquet')}'""")
    con.sql("CREATE TABLE fw AS SELECT ST_Union_Agg(ST_Buffer(g, 120.0)) AS u FROM s0 WHERE rt2 = 'SIG2' AND class IN ('motorway','trunk')")
    con.sql(f"""CREATE TABLE s AS SELECT s0.*, CASE
          WHEN rt2 = 'SIG2' THEN NULL
          WHEN regexp_matches(nm, '{FRONT}') AND NOT regexp_matches(nm, '{NOTFRONT}') THEN 'front'
          WHEN regexp_matches(nm, '{OLD}') AND regexp_matches(nm, '{HWYW}|{DESIG}') THEN 'old'
          WHEN regexp_matches(nm, '{DESIG}') AND NOT regexp_matches(nm, '{EXCL}') THEN
               CASE WHEN class NOT IN ('motorway','trunk','primary') AND ST_Within(s0.g, fw.u) THEN 'front' ELSE 'cur' END
          WHEN regexp_matches(nm, '{HWYW}') AND NOT regexp_matches(nm, '{EXCL}') THEN 'hwyw'
          ELSE NULL END AS cat
        FROM s0, fw""")
    con.sql("DELETE FROM s WHERE cat IS NULL")
    print(reg, con.sql("SELECT cat, cg, round(sum(ST_Length(g))/1000,1) km, count(*) n FROM s GROUP BY 1,2 ORDER BY 1,2").df().to_dict("records"), flush=True)
    out = pd.read_csv(ref(reg, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    for band, expr in {"in": "g", "ob": "ST_Difference(ST_Buffer(g, 30.0), g)"}.items():
        con.sql(f"CREATE OR REPLACE TABLE b AS SELECT GEOID, {expr} AS b FROM tr")
        aggs = ", ".join(f"coalesce(sum(km) FILTER (WHERE cat = '{c}' AND cg = '{g}'), 0) AS u_{c}_{g}_{band}"
                         for c in ["cur", "front", "hwyw", "old"] for g in ["nm", "lo"])
        df = con.sql(f"""WITH x AS (SELECT b.GEOID, s.cat, s.cg, ST_Length(ST_Intersection(s.g, b.b))/1000 AS km
                         FROM s JOIN b ON ST_Intersects(s.g, b.b)) SELECT GEOID, {aggs} FROM x GROUP BY 1""").df()
        out = out.merge(df, on="GEOID", how="left")
    parts.append(out.fillna(0))
    print(reg, "done", round(time.time() - t0), "s", flush=True)
U = pd.concat(parts, ignore_index=True)
U.to_parquet(ROOT / "research" / "roads" / "unsigned.parquet", index=False)
