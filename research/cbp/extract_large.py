"""Building-level table of large Overture buildings (>= 1000 m2 in EPSG:5070) for flexible aggregation.

Per building: tract (lon/lat centroid), area, perimeter, compactness P^2/A, floors, height, source, subtype, class,
number of Overture places inside the footprint, and the place mix inside (BrightQuery / meta / b2b).
Usage: python -I research/cbp/extract_large.py REGION -> research/cbp/large_<region>.parquet
"""
import sys, time
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]
r = sys.argv[1]
P = (ROOT / f"data/reference/{r}/{r}-overture-pois.parquet").as_posix()
B = (ROOT / f"data/reference/{r}/{r}-overture-buildings.parquet").as_posix()
T = (ROOT / f"data/strata/{r}/{r}-census-tracts.parquet").as_posix()
t0 = time.time()
con = duckdb.connect()
con.sql("LOAD spatial")
X = "ST_Transform(geometry, 'EPSG:4326', 'EPSG:5070', always_xy := true)"
con.sql(f"CREATE TABLE tr AS SELECT GEOID, geometry::GEOMETRY AS g4 FROM '{T}'")
con.sql(f"""CREATE TABLE L0 AS SELECT id, geometry::GEOMETRY AS g, ST_Centroid(geometry::GEOMETRY) AS c,
    coalesce(sources[1].dataset, 'unknown') AS ds, subtype, class, height, num_floors,
    ST_Area({X}) AS a, ST_Perimeter({X}) AS per
    FROM '{B}' WHERE (bbox.xmax - bbox.xmin) * (bbox.ymax - bbox.ymin) > 5e-8""")
con.sql("DELETE FROM L0 WHERE a < 1000")
con.sql("CREATE TABLE L AS SELECT t.GEOID, L0.* FROM L0 JOIN tr t ON ST_Intersects(L0.c, t.g4)")
con.sql(f"""CREATE TABLE p AS SELECT geometry::GEOMETRY AS g,
    list_contains([s.dataset for s in coalesce(sources, [])], 'BrightQuery') AS isbq,
    list_contains([s.dataset for s in coalesce(sources, [])], 'meta') AS ismeta, taxonomy.hierarchy[1] AS h1
    FROM '{P}'""")
con.sql("""CREATE TABLE LP AS SELECT L.id, count(*) AS np, count(*) FILTER (WHERE isbq) AS np_bq,
    count(*) FILTER (WHERE ismeta) AS np_meta,
    count(*) FILTER (WHERE h1 IN ('food_and_drink','shopping','lifestyle_services')) AS np_cons
    FROM L JOIN p ON ST_Intersects(L.g, p.g) GROUP BY L.id""")
df = con.sql("""SELECT L.GEOID, L.id, L.ds, L.subtype, L.class, L.height, L.num_floors, L.a, L.per,
    L.per * L.per / L.a AS compact, coalesce(LP.np, 0) AS np, coalesce(LP.np_bq, 0) AS np_bq,
    coalesce(LP.np_meta, 0) AS np_meta, coalesce(LP.np_cons, 0) AS np_cons
    FROM L LEFT JOIN LP ON L.id = LP.id""").df()
df.insert(0, "region", r)
df.to_parquet(ROOT / "research" / "cbp" / f"large_{r}.parquet", index=False)
print(f"[{r}] {len(df)} large buildings, {time.time()-t0:.0f}s", flush=True)
