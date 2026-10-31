"""Region-edge features (new mechanism): the challenge layers are cut at the region outline, so an Overture
highway copy lying 1-30 m OUTSIDE the region is absent from our data, while the official reference line ON the
tract boundary (= region boundary) still counts in the edge tract (closed-polygon clip). Interior tracts get this
boundary highway into R_hat through the outer band (routes4 ob/oo, bcov); edge tracts cannot.

Per tract (EPSG:5070):
  e_km       km of tract boundary on the region outline (within 1 m)
  e_sig_in   signed (SIG2) km inside the tract within 30 m of the region outline   (copies that fell inside)
  e_sigc_in  same, weighted by n_sig (concurrency)
  e_nm_in    named-class (motorway..secondary) km inside within 30 m of the outline
  e_cov      length of the region-outline part of the boundary within 15 m of a signed road (inside copies only)
  e_x        number of road segments (any drivable class) touching the outline (crossings / cut stubs)
  e_sig_x    number of signed segments touching the outline
  perim_km   tract perimeter
Reads only the permitted Overture roads, tract polygons and AOI outlines.
Usage: python research/roads/edge.py -> research/roads/edge.parquet
"""
import sys, time
from pathlib import Path
import duckdb, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from features import DATA, ref, to5070  # noqa
from routes2 import RT2_SQL  # noqa
from routes4 import REAL  # noqa

REG = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]
parts = []
for reg in REG:
    t0 = time.time()
    con = duckdb.connect(); con.sql("LOAD spatial")
    tp = (DATA / "strata" / reg / f"{reg}-census-tracts.parquet").as_posix()
    ap = (DATA / "boundaries" / f"{reg}-aoi.geojson").as_posix()
    con.sql(f"CREATE TABLE tr AS SELECT GEOID, {to5070()}::GEOMETRY AS g FROM '{tp}'")
    con.sql(f"CREATE TABLE aoi AS SELECT ST_Boundary({to5070('geom')}) AS b FROM ST_Read('{ap}')")
    con.sql("CREATE TABLE eb AS SELECT ST_Buffer(b, 1.0) AS b1, ST_Buffer(b, 30.0) AS b30, ST_Buffer(b, 15.0) AS b15, b FROM aoi")
    con.sql("""CREATE TABLE te AS SELECT GEOID, g, ST_Perimeter(g)/1000 AS perim_km,
               ST_Intersection(ST_Boundary(g), eb.b1) AS eline,
               ST_Intersection(g, eb.b30) AS eband
               FROM tr, eb WHERE ST_Intersects(ST_Boundary(g), eb.b1)""")
    con.sql(f"""CREATE TABLE rs AS SELECT ({RT2_SQL}) AS rt2, class,
        greatest(1, len(list_distinct([coalesce(r.network,'')||'|'||coalesce(r.ref,'') for r in coalesce(routes, []) if {REAL}]))) AS n_sig,
        {to5070()}::GEOMETRY AS g FROM '{ref(reg, 'overture-roads.parquet')}'""")
    base = con.sql("SELECT GEOID, perim_km, ST_Length(eline)/1000 AS e_km FROM te").df()
    x = con.sql("""SELECT te.GEOID,
          sum(CASE WHEN s.rt2='SIG2' THEN ST_Length(ST_Intersection(s.g, te.eband)) ELSE 0 END)/1000 AS e_sig_in,
          sum(CASE WHEN s.rt2='SIG2' THEN s.n_sig*ST_Length(ST_Intersection(s.g, te.eband)) ELSE 0 END)/1000 AS e_sigc_in,
          sum(CASE WHEN s.class IN ('motorway','trunk','primary','secondary') THEN ST_Length(ST_Intersection(s.g, te.eband)) ELSE 0 END)/1000 AS e_nm_in
        FROM te JOIN rs s ON ST_Intersects(s.g, te.eband) GROUP BY 1""").df()
    y = con.sql("""SELECT te.GEOID, count(*) AS e_x, count(*) FILTER (WHERE s.rt2='SIG2') AS e_sig_x
        FROM te JOIN rs s ON ST_Intersects(s.g, ST_Buffer(te.eline, 0.5)) GROUP BY 1""").df()
    # coverage of the outline part of the boundary by signed roads within 15 m (visible inside copies)
    con.sql("CREATE TABLE sg AS SELECT ST_Union_Agg(ST_Buffer(g, 15.0)) AS u FROM rs WHERE rt2='SIG2'")
    z = con.sql("""SELECT te.GEOID, ST_Length(ST_Intersection(te.eline, sg.u))/1000 AS e_cov FROM te, sg""").df()
    out = base.merge(x, on="GEOID", how="left").merge(y, on="GEOID", how="left").merge(z, on="GEOID", how="left").fillna(0)
    out["region"] = reg
    parts.append(out)
    print(reg, len(out), "edge tracts", round(time.time() - t0), "s", out[["e_km", "e_sig_in", "e_nm_in", "e_cov", "e_x"]].sum().round(1).to_dict(), flush=True)
E = pd.concat(parts, ignore_index=True)
E.to_parquet(ROOT / "research" / "roads" / "edge.parquet", index=False)
