"""Per-tract Overture place / building attributes for the CBP-half and building-half candidate search.

Reads only Overture places / buildings and the tract polygons (no removed layer). Places by ST_Intersects with the
tract polygon in lon/lat (incl. closed and uncategorised places); buildings by lon/lat centroid in tract.
Usage: python -I research/cbp/extract.py REGION  ->  research/cbp/ext_<region>.parquet, research/cbp/zip_<region>.parquet
"""
import sys, time
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]
r = sys.argv[1]
OUT = ROOT / "research" / "cbp"
P = (ROOT / f"data/reference/{r}/{r}-overture-pois.parquet").as_posix()
B = (ROOT / f"data/reference/{r}/{r}-overture-buildings.parquet").as_posix()
T = (ROOT / f"data/strata/{r}/{r}-census-tracts.parquet").as_posix()
for p in (P, B, T):
    assert not any(k in p.lower() for k in ("tiger", "microsoft-buildings", "hifld", "cbp_", "coverage-gap")), p
t0 = time.time()
con = duckdb.connect()
con.sql("LOAD spatial")
con.sql("SET preserve_insertion_order = false")
X = "ST_Transform(geometry, 'EPSG:4326', 'EPSG:5070', always_xy := true)"
con.sql(f"CREATE TABLE tr AS SELECT GEOID, geometry::GEOMETRY AS g4 FROM '{T}'")
B2B = ("'b2b_service','professional_service','legal_service','corporate_or_business_office','technical_service',"
       "'building_or_construction_service','shipping_or_delivery_service','printing_service','design_service',"
       "'media_service','industrial_facility_or_service','security_service','telecommunications_service',"
       "'environmental_or_ecological_service','agricultural_service','storage_facility','home_service'")
con.sql(f"""CREATE TABLE p AS SELECT id, geometry::GEOMETRY AS g,
    list_distinct([s.dataset for s in coalesce(sources, [])]) AS dss,
    operating_status AS ost, taxonomy.hierarchy[1] AS h1, taxonomy.hierarchy[2] AS h2, basic_category AS bc,
    categories."primary" AS cat, confidence AS conf, addresses[1].postcode AS pc
    FROM '{P}'""")
con.sql("CREATE TABLE pt AS SELECT t.GEOID, p.* FROM p JOIN tr t ON ST_Intersects(p.g, t.g4)")
print(f"[{r}] places joined {time.time()-t0:.0f}s", flush=True)
pl = con.sql(f"""SELECT GEOID, count(*) AS n,
    count(*) FILTER (WHERE list_contains(dss, 'BrightQuery')) AS bq,
    count(*) FILTER (WHERE list_contains(dss, 'BrightQuery') AND NOT list_contains(dss, 'meta')
                     AND NOT list_contains(dss, 'Microsoft') AND NOT list_contains(dss, 'Foursquare')) AS bq_only,
    count(*) FILTER (WHERE list_contains(dss, 'meta')) AS meta,
    count(*) FILTER (WHERE list_contains(dss, 'Microsoft')) AS msft,
    count(*) FILTER (WHERE list_contains(dss, 'Foursquare')) AS fsq,
    count(*) FILTER (WHERE list_contains(dss, 'AllThePlaces')) AS atp,
    count(*) FILTER (WHERE list_contains(dss, 'DAC')) AS dac,
    count(*) FILTER (WHERE ost = 'permanently_closed') AS closed,
    count(*) FILTER (WHERE ost IS NULL) AS ost_null,
    count(*) FILTER (WHERE h1 IS NULL) AS tax_null,
    count(*) FILTER (WHERE h2 IN ({B2B}) OR bc = 'manufacturer') AS b2b,
    count(*) FILTER (WHERE h1 IN ('food_and_drink','shopping','lifestyle_services','lodging','arts_and_entertainment')) AS consumer,
    count(*) FILTER (WHERE h1 = 'health_care') AS health,
    count(*) FILTER (WHERE h1 = 'community_and_government' OR h1 = 'geographic_entities'
                     OR h2 IN ('historic_site','memorial_site') OR bc IN ('park')) AS noncbp,
    count(*) FILTER (WHERE h2 = 'place_of_worship' OR h2 = 'religious_organization') AS relig,
    count(*) FILTER (WHERE conf < 0.5) AS conf_lt50,
    count(*) FILTER (WHERE pc IS NULL) AS no_pc
    FROM pt GROUP BY GEOID""").df()
zp = con.sql("""SELECT GEOID, left(pc, 5) AS zip, count(*) AS n,
    count(*) FILTER (WHERE list_contains(dss, 'BrightQuery')) AS bq FROM pt WHERE pc IS NOT NULL GROUP BY 1, 2""").df()
zp.to_parquet(OUT / f"zip_{r}.parquet", index=False)
print(f"[{r}] places agg {time.time()-t0:.0f}s", flush=True)
con.sql(f"""CREATE TABLE b AS SELECT id, ST_Centroid(geometry::GEOMETRY) AS c, coalesce(sources[1].dataset, 'unknown') AS ds,
    subtype, class, height, num_floors, ST_Area({X}) AS a FROM '{B}'""")
con.sql("ALTER TABLE b ADD COLUMN fl DOUBLE")
con.sql("UPDATE b SET fl = greatest(1, coalesce(num_floors, round(height / 3.5), 1))")
con.sql("CREATE TABLE bt AS SELECT t.GEOID, b.* FROM b JOIN tr t ON ST_Intersects(b.c, t.g4)")
print(f"[{r}] buildings joined {time.time()-t0:.0f}s", flush=True)
NR = "subtype IN ('commercial','industrial','civic','medical','education','transportation','service','entertainment','military')"
CI = ("(subtype IN ('commercial','industrial') OR class IN ('office','warehouse','retail','industrial','commercial',"
      "'manufacture','factory','supermarket','hotel'))")
RES = "subtype = 'residential'"
MS = "ds = 'Microsoft ML Buildings'"
bl = con.sql(f"""SELECT GEOID, count(*) AS b_n,
    count(*) FILTER (WHERE {MS}) AS b_ms, count(*) FILTER (WHERE ds = 'OpenStreetMap') AS b_osm,
    count(*) FILTER (WHERE ds = 'Esri Community Maps') AS b_esri,
    sum(a) AS a_all, sum(a) FILTER (WHERE {MS}) AS a_ms, sum(a) FILTER (WHERE ds = 'OpenStreetMap') AS a_osm,
    sum(a) FILTER (WHERE ds = 'Esri Community Maps') AS a_esri,
    median(a) FILTER (WHERE {MS}) AS med_ms, median(a) FILTER (WHERE NOT {MS}) AS med_nms,
    count(*) FILTER (WHERE a < 40) AS n_lt40, count(*) FILTER (WHERE a < 40 AND {MS}) AS n_lt40_ms,
    count(*) FILTER (WHERE a < 40 AND NOT {MS}) AS n_lt40_nms,
    count(*) FILTER (WHERE a >= 1000 AND NOT coalesce({RES}, false)) AS n_1k, count(*) FILTER (WHERE a >= 2000) AS n_2k,
    count(*) FILTER (WHERE a >= 5000) AS n_5k, count(*) FILTER (WHERE a >= 10000) AS n_10k,
    count(*) FILTER (WHERE a >= 2000 AND NOT {MS}) AS n_2k_nms,
    sum(a) FILTER (WHERE a >= 1000 AND NOT coalesce({RES}, false)) AS a_1k,
    sum(a * fl) FILTER (WHERE a >= 1000 AND NOT coalesce({RES}, false)) AS fa_1k,
    sum(a) FILTER (WHERE a >= 2000 AND NOT {MS}) AS a_2k_nms,
    count(*) FILTER (WHERE {NR}) AS n_nr, sum(a) FILTER (WHERE {NR}) AS a_nr, sum(a * fl) FILTER (WHERE {NR}) AS fa_nr,
    count(*) FILTER (WHERE {CI}) AS n_ci, sum(a) FILTER (WHERE {CI}) AS a_ci, sum(a * fl) FILTER (WHERE {CI}) AS fa_ci,
    count(*) FILTER (WHERE subtype = 'industrial' OR class IN ('industrial','warehouse','manufacture','factory')) AS n_ind,
    count(*) FILTER (WHERE class = 'office') AS n_office,
    count(*) FILTER (WHERE subtype = 'commercial' OR class IN ('retail','commercial','supermarket')) AS n_comm,
    count(*) FILTER (WHERE {RES}) AS n_res, sum(a) FILTER (WHERE {RES}) AS a_res,
    count(*) FILTER (WHERE subtype = 'agricultural' OR subtype = 'outbuilding') AS n_agout,
    count(*) FILTER (WHERE height >= 15) AS n_tall, sum(a * fl) FILTER (WHERE height >= 15) AS fa_tall,
    count(*) FILTER (WHERE height IS NOT NULL) AS n_h, sum(a * fl) AS fa_all
    FROM bt GROUP BY GEOID""").df()
print(f"[{r}] buildings agg {time.time()-t0:.0f}s", flush=True)
# occupancy of large (>= 1000 m2) non-residential buildings by places
con.sql(f"""CREATE TABLE L AS SELECT x.id, s.GEOID, s.a, s.fl, s.ds, x.geometry::GEOMETRY AS g
    FROM '{B}' x JOIN (SELECT id, GEOID, a, fl, ds FROM bt WHERE a >= 1000 AND NOT coalesce({RES}, false)) s ON x.id = s.id""")
con.sql("CREATE TABLE LP AS SELECT L.id, count(*) AS np FROM L JOIN p ON ST_Intersects(L.g, p.g) GROUP BY L.id")
oc = con.sql("""SELECT L.GEOID, count(*) FILTER (WHERE LP.np IS NULL) AS n_1k_empty,
    sum(L.a) FILTER (WHERE LP.np IS NULL) AS a_1k_empty, sum(L.a * L.fl) FILTER (WHERE LP.np IS NULL) AS fa_1k_empty,
    count(*) FILTER (WHERE LP.np IS NULL AND L.a >= 2000) AS n_2k_empty,
    count(*) FILTER (WHERE LP.np IS NULL AND L.a >= 5000) AS n_5k_empty,
    coalesce(sum(LP.np), 0) AS p_in_1k, count(*) FILTER (WHERE LP.np >= 10) AS n_1k_p10, max(LP.np) AS p_in_1k_max
    FROM L LEFT JOIN LP ON L.id = LP.id GROUP BY L.GEOID""").df()
print(f"[{r}] occupancy {time.time()-t0:.0f}s", flush=True)
df = con.sql("SELECT GEOID FROM tr").df()
for part in (pl, bl, oc):
    df = df.merge(part, on="GEOID", how="left")
df = df.fillna({c: 0 for c in df.columns if c not in ("GEOID", "med_ms", "med_nms")})
df.insert(1, "region", r)
df.to_parquet(OUT / f"ext_{r}.parquet", index=False)
print(f"[{r}] done {time.time()-t0:.0f}s rows {len(df)}", flush=True)
