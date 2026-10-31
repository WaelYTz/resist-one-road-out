"""Per-tract features from the PERMITTED challenge data only.

Inputs (all from the public challenge bundle):
  reference/<region>/<region>-overture-{roads,buildings,pois,infrastructure,rail}.parquet
  reference/<region>/<region>-census-acs-housing.parquet
  strata/<region>/<region>-census-tracts.parquet   (tract polygons)
Never reads TIGER / Microsoft footprints / HIFLD / CBP / coverage-gap files.

Usage: python src/features.py [region ...]  ->  features/<region>-features.parquet
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = Path(os.environ.get("BB_FEATURES_DIR", ROOT / "features"))   # override for a from-scratch rebuild check
REGIONS = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]
FORBIDDEN = ("tiger", "microsoft-buildings", "hifld", "cbp", "coverage-gap")

NAMED = "('motorway','trunk','primary','secondary')"
SCHOOLS = "('elementary_school','middle_school','high_school','school','private_school','public_school')"
BAND_M = 30.0  # outer/inner boundary band width (m)


def ref(region, layer):
    p = DATA / "reference" / region / f"{region}-{layer}"
    assert not any(k in p.name for k in FORBIDDEN), p
    return p.as_posix()


def to5070(col="geometry"):
    return f"ST_Transform({col}, 'EPSG:4326', 'EPSG:5070', always_xy := true)"


# route type of a segment from its Overture `routes` networks (OSM route relations)
ROUTE_TYPE_SQL = r"""
CASE
 WHEN list_bool_or([r.network = 'US:I' for r in coalesce(routes, [])]) THEN 'I'
 WHEN list_bool_or([r.network = 'US:US' for r in coalesce(routes, [])]) THEN 'US'
 WHEN list_bool_or([regexp_matches(r.network, '^US:[A-Z]{2}$') for r in coalesce(routes, [])]) THEN 'ST'
 WHEN list_bool_or([regexp_matches(r.network, 'Turnpike|Toll|Tollway|Expressway|Parkway', 'i') for r in coalesce(routes, [])]) THEN 'TPK'
 WHEN list_bool_or([regexp_matches(r.network, '^US:TX:(FM|RM|PR|RE|NASA|Beltway)') for r in coalesce(routes, [])]) THEN 'FM'
 WHEN list_bool_or([regexp_matches(r.network, 'Business|Historic|Byway|Truck|Alternate|Bypass|Spur|Loop|Scenic|Connector', 'i') for r in coalesce(routes, [])]) THEN 'BUS'
 WHEN list_bool_or([regexp_matches(r.network, '^US:[A-Z]{2}:') for r in coalesce(routes, [])]) THEN 'CTY'
 WHEN len(coalesce(routes, [])) > 0 THEN 'OTH'
 ELSE 'NONE' END
"""

CLASS_GRP_SQL = f"CASE WHEN class IN {NAMED} THEN 'nm' WHEN class = 'tertiary' THEN 'te' ELSE 'lo' END"

NAME_HWY_SQL = r"""regexp_matches(coalesce(nm, ''),
  '(^|\b)(I-?\s?\d|Interstate|US\s?(Hwy|Highway|Route|-)?\s?\d|U\.S\.|State\s(Highway|Hwy|Route|Rte)|SH[\s-]\d|OK[\s-]\d|AZ[\s-]\d|CA[\s-]\d|SR[\s-]?\d|State Rte|FM[\s-]\d|RM[\s-]\d|Farm[\s-]to[\s-]Market|Ranch[\s-]to[\s-]Market|Loop\s\d|Spur\s\d|Highway\s\d|Hwy\s\d|Business\s\d)', 'i')"""

FIRE_RX = r"(fire\s*(station|dep|dept|department|district|rescue|company|hall|protection|authority|co\b|house)|volunteer fire|\bvfd\b|\bfd\b|fire\s*&\s*rescue|fire and rescue|firehouse|bomberos|fire stn|engine co|station \d+.*fire)"
EMS_RX = r"(\bems\b|ambulance|emergency medical|paramedic|rescue squad|\bmedic\s*\d)"
SCHOOL_RX = r"(elementary|middle school|high school|junior high|primary school|intermediate school|\bisd\b|\bk-?8\b|\bk-?12\b|preparatory|prep school|charter school|\bacademy\b|school$|\bschool\b)"


def build(region: str) -> pd.DataFrame:
    t0 = time.time()
    con = duckdb.connect()
    try:
        con.sql("LOAD spatial;")
    except duckdb.Error:
        con.sql("INSTALL spatial; LOAD spatial;")
    ss = pd.read_csv(ref(region, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    con.register("ss", ss)
    tracts_path = (DATA / "strata" / region / f"{region}-census-tracts.parquet").as_posix()

    # all region tract polygons (incl. unscored ones, so neighbour/boundary logic is right)
    con.sql(f"""
        CREATE TABLE tr AS
        SELECT GEOID, geometry::GEOMETRY AS g4, {to5070()}::GEOMETRY AS g
        FROM '{tracts_path}'
    """)
    con.sql(f"""
        CREATE TABLE tr_band AS
        SELECT GEOID,
               ST_Difference(ST_Buffer(g, {BAND_M}), g) AS outer_b,
               ST_Difference(g, ST_Buffer(g, -{BAND_M})) AS inner_b,
               ST_Area(g) AS area_m2, ST_Perimeter(g) AS perim_m
        FROM tr
    """)
    print(f"  [{region}] tracts {time.time()-t0:.0f}s", flush=True)

    # ---------------- roads ----------------
    con.sql(f"""
        CREATE TABLE seg AS
        SELECT id, class, names."primary" AS nm,
               {ROUTE_TYPE_SQL} AS rt,
               len(coalesce(routes, [])) AS n_routes,
               list_max([try_cast(left(s.update_time, 4) AS INT) FOR s IN coalesce(sources, [])]) AS upd_year,
               list_min([try_cast(regexp_extract(s.record_id, '@(\\d+)$', 1) AS INT) FOR s IN coalesce(sources, [])]) AS osm_ver,
               {to5070()}::GEOMETRY AS g
        FROM '{ref(region, 'overture-roads.parquet')}'
    """)
    con.sql(f"ALTER TABLE seg ADD COLUMN cg VARCHAR; UPDATE seg SET cg = {CLASS_GRP_SQL};")
    con.sql(f"ALTER TABLE seg ADD COLUMN name_hwy BOOLEAN; UPDATE seg SET name_hwy = {NAME_HWY_SQL};")
    con.sql("""
        CREATE TABLE rp AS
        SELECT t.GEOID, s.class, s.cg, s.rt, s.name_hwy, s.upd_year, s.osm_ver,
               ST_Length(ST_Intersection(s.g, t.g)) / 1000.0 AS km
        FROM seg s JOIN tr t ON ST_Intersects(s.g, t.g)
    """)
    print(f"  [{region}] road clip {time.time()-t0:.0f}s", flush=True)

    rt_list = ["I", "US", "ST", "TPK", "FM", "BUS", "CTY", "OTH", "NONE"]
    aggs = [
        "sum(km) AS rd_km_all",
        f"coalesce(sum(km) FILTER (WHERE class IN {NAMED}), 0) AS rd_km_named",
    ]
    for c in ["motorway", "trunk", "primary", "secondary", "tertiary", "residential", "unclassified"]:
        aggs.append(f"coalesce(sum(km) FILTER (WHERE class = '{c}'), 0) AS rd_km_{c}")
    for r in rt_list:
        for g in ["nm", "te", "lo"]:
            aggs.append(f"coalesce(sum(km) FILTER (WHERE rt = '{r}' AND cg = '{g}'), 0) AS rd_{r}_{g}")
    aggs += [
        "coalesce(sum(km) FILTER (WHERE name_hwy AND rt = 'NONE' AND cg = 'nm'), 0) AS rd_namehwy_noroute_nm",
        "coalesce(sum(km) FILTER (WHERE name_hwy AND rt = 'NONE' AND cg <> 'nm'), 0) AS rd_namehwy_noroute_low",
        f"coalesce(sum(km) FILTER (WHERE class IN {NAMED} AND upd_year < 2011), 0) AS rd_named_stale2010",
        f"coalesce(sum(km) FILTER (WHERE class IN {NAMED} AND osm_ver <= 2), 0) AS rd_named_ver_le2",
        f"coalesce(sum(km) FILTER (WHERE upd_year < 2011), 0) AS rd_all_stale2010",
        f"coalesce(sum(km) FILTER (WHERE osm_ver <= 1), 0) AS rd_all_ver1",
        "count(DISTINCT class) AS rd_n_classes",
    ]
    roads = con.sql(f"SELECT GEOID, {', '.join(aggs)} FROM rp GROUP BY GEOID").df()

    # boundary bands: highway-ish roads hugging the tract boundary from outside / inside
    con.sql("""
        CREATE TABLE hseg AS SELECT * FROM seg
        WHERE cg IN ('nm', 'te') OR rt <> 'NONE' OR name_hwy
    """)
    band_aggs = []
    for side in ["outer_b", "inner_b"]:
        con.sql(f"""
            CREATE TABLE bp_{side} AS
            SELECT b.GEOID, s.cg, s.rt, ST_Length(ST_Intersection(s.g, b.{side})) / 1000.0 AS km
            FROM hseg s JOIN tr_band b ON ST_Intersects(s.g, b.{side})
        """)
        tag = "ob" if side == "outer_b" else "ib"
        df = con.sql(f"""
            SELECT GEOID,
              coalesce(sum(km) FILTER (WHERE cg = 'nm'), 0) AS {tag}_nm,
              coalesce(sum(km) FILTER (WHERE cg = 'nm' AND rt <> 'NONE'), 0) AS {tag}_nm_route,
              coalesce(sum(km) FILTER (WHERE cg <> 'nm' AND rt <> 'NONE'), 0) AS {tag}_low_route,
              coalesce(sum(km) FILTER (WHERE rt IN ('I','US','ST')), 0) AS {tag}_sig,
              coalesce(sum(km) FILTER (WHERE cg = 'te' AND rt = 'NONE'), 0) AS {tag}_te_noroute
            FROM bp_{side} GROUP BY GEOID
        """).df()
        band_aggs.append(df)
    print(f"  [{region}] road bands {time.time()-t0:.0f}s", flush=True)

    # unfiltered roads: service/track/path totals (mapping-effort proxies)
    unf = con.sql(f"""
        WITH u AS (
          SELECT class, {to5070()}::GEOMETRY AS g FROM '{ref(region, 'overture-roads-unfiltered.parquet')}'
          WHERE class NOT IN ('motorway','trunk','primary','secondary','tertiary','residential','unclassified')
        )
        SELECT t.GEOID,
          sum(ST_Length(ST_Intersection(u.g, t.g))) FILTER (WHERE class = 'service') / 1000 AS rdu_km_service,
          sum(ST_Length(ST_Intersection(u.g, t.g))) FILTER (WHERE class = 'track') / 1000 AS rdu_km_track,
          sum(ST_Length(ST_Intersection(u.g, t.g))) FILTER (WHERE class NOT IN ('service','track')) / 1000 AS rdu_km_other
        FROM u JOIN tr t ON ST_Intersects(u.g, t.g) GROUP BY t.GEOID
    """).df()
    print(f"  [{region}] unfiltered roads {time.time()-t0:.0f}s", flush=True)

    rail = con.sql(f"""
        WITH r AS (SELECT {to5070()}::GEOMETRY AS g FROM '{ref(region, 'overture-rail.parquet')}')
        SELECT t.GEOID, sum(ST_Length(ST_Intersection(r.g, t.g))) / 1000 AS rail_km
        FROM r JOIN tr t ON ST_Intersects(r.g, t.g) GROUP BY t.GEOID
    """).df()

    # ---------------- buildings: source-CRS centroid in tract ----------------
    con.sql(f"""
        CREATE TABLE bc AS
        SELECT ST_Centroid(geometry::GEOMETRY) AS c,
               coalesce(sources[1].dataset, 'unknown') AS ds,
               class, subtype, names."primary" AS bnm,
               ST_Area({to5070()}) AS a
        FROM '{ref(region, 'overture-buildings.parquet')}'
    """)
    bld = con.sql(f"""
        SELECT t.GEOID,
          count(*) AS b_n,
          count(*) FILTER (WHERE ds = 'OpenStreetMap') AS b_osm,
          count(*) FILTER (WHERE ds = 'Microsoft ML Buildings') AS b_ms,
          count(*) FILTER (WHERE ds = 'Esri Community Maps') AS b_esri,
          count(*) FILTER (WHERE ds ILIKE '%google%') AS b_google,
          count(*) FILTER (WHERE ds NOT IN ('OpenStreetMap','Microsoft ML Buildings','Esri Community Maps') AND ds NOT ILIKE '%google%') AS b_other,
          sum(a) AS b_area,
          sum(a) FILTER (WHERE ds = 'OpenStreetMap') AS b_area_osm,
          sum(a) FILTER (WHERE ds = 'Esri Community Maps') AS b_area_esri,
          sum(a) FILTER (WHERE ds = 'Microsoft ML Buildings') AS b_area_ms,
          count(*) FILTER (WHERE a < 30) AS b_small,
          count(*) FILTER (WHERE a > 2000) AS b_large,
          count(*) FILTER (WHERE ds = 'OpenStreetMap' AND a > 2000) AS b_large_osm,
          count(*) FILTER (WHERE ds = 'Esri Community Maps' AND a > 2000) AS b_large_esri,
          count(*) FILTER (WHERE class = 'fire_station' OR regexp_matches(lower(coalesce(bnm,'')), '{FIRE_RX}')) AS b_fire,
          count(*) FILTER (WHERE class = 'school' OR subtype = 'education') AS b_school,
          count(*) FILTER (WHERE class IN ('house','detached','residential','apartments','semidetached_house','static_caravan','terrace')) AS b_resid_osm
        FROM bc JOIN tr t ON ST_Intersects(bc.c, t.g4)
        GROUP BY t.GEOID
    """).df()
    print(f"  [{region}] buildings {time.time()-t0:.0f}s", flush=True)

    # ---------------- places ----------------
    con.sql(f"""
        CREATE TABLE p AS
        SELECT geometry::GEOMETRY AS g, categories."primary" AS cat,
               coalesce(categories.alternate, []) AS alt,
               basic_category AS bcat, confidence AS conf,
               lower(coalesce(names."primary", '')) AS nm,
               coalesce(sources[1].dataset, 'unknown') AS ds,
               list_transform(coalesce(sources, []), s -> s.dataset) AS dss,
               len(coalesce(addresses, [])) > 0 AS has_addr,
               len(coalesce(websites, [])) + len(coalesce(phones, [])) > 0 AS has_contact,
               operating_status AS ostat
        FROM '{ref(region, 'overture-pois.parquet')}'
    """)
    poi = con.sql(f"""
        SELECT t.GEOID,
          count(*) AS p_n,
          count(*) FILTER (WHERE conf >= 0.5) AS p_conf50,
          count(*) FILTER (WHERE conf >= 0.8) AS p_conf80,
          count(*) FILTER (WHERE conf < 0.3) AS p_conf_lt30,
          avg(conf) AS p_conf_mean,
          count(*) FILTER (WHERE cat IS NULL) AS p_nocat,
          count(*) FILTER (WHERE cat = 'fire_department') AS p_fire,
          count(*) FILTER (WHERE cat = 'ambulance_and_ems_services') AS p_ems,
          count(*) FILTER (WHERE cat IN {SCHOOLS}) AS p_school,
          count(*) FILTER (WHERE cat = 'hospital') AS p_hospital,
          count(*) FILTER (WHERE cat = 'police_department') AS p_police,
          count(*) FILTER (WHERE cat = 'fire_protection_service') AS p_fireprot,
          count(*) FILTER (WHERE cat IS DISTINCT FROM 'fire_department' AND regexp_matches(nm, '{FIRE_RX}')) AS p_fire_nameoth,
          count(*) FILTER (WHERE cat IS DISTINCT FROM 'fire_department' AND list_contains(alt, 'fire_department')) AS p_fire_altoth,
          count(*) FILTER (WHERE cat = 'fire_department' AND regexp_matches(nm, '{FIRE_RX}')) AS p_fire_named,
          count(*) FILTER (WHERE cat IS DISTINCT FROM 'ambulance_and_ems_services' AND regexp_matches(nm, '{EMS_RX}')) AS p_ems_nameoth,
          count(*) FILTER (WHERE cat IS DISTINCT FROM 'ambulance_and_ems_services' AND list_contains(alt, 'ambulance_and_ems_services')) AS p_ems_altoth,
          count(*) FILTER (WHERE cat NOT IN {SCHOOLS} AND regexp_matches(nm, '{SCHOOL_RX}')) AS p_school_nameoth,
          count(*) FILTER (WHERE (cat IS NULL OR cat NOT IN {SCHOOLS}) AND len(list_intersect(alt, ['elementary_school','middle_school','high_school','school','private_school','public_school'])) > 0) AS p_school_altoth,
          count(*) FILTER (WHERE cat IN ('preschool','day_care_preschool','child_care_and_day_care','college_university','educational_services','education','charter_school','specialty_school','vocational_and_technical_school')) AS p_edu_other,
          count(*) FILTER (WHERE ds = 'meta') AS p_src_meta,
          count(*) FILTER (WHERE ds = 'Microsoft') AS p_src_msft,
          count(*) FILTER (WHERE ds IN ('Overture','Overture-signals')) AS p_src_overture,
          count(*) FILTER (WHERE ds = 'Foursquare') AS p_src_fsq,
          count(*) FILTER (WHERE list_contains(dss, 'BrightQuery')) AS p_src_bq,
          count(*) FILTER (WHERE list_contains(dss, 'AllThePlaces')) AS p_src_atp,
          count(*) FILTER (WHERE len(dss) > 1) AS p_multisrc,
          count(*) FILTER (WHERE has_addr) AS p_addr,
          count(*) FILTER (WHERE has_contact) AS p_contact,
          count(*) FILTER (WHERE ostat IS NOT NULL AND ostat <> 'open') AS p_notopen,
          count(*) FILTER (WHERE regexp_matches(coalesce(cat,''), 'church|religious|mosque|temple|synagogue|baptist|methodist|catholic|cathedral')) AS p_relig,
          count(*) FILTER (WHERE regexp_matches(coalesce(cat,''), 'park|landmark|lake|river|beach|trail|campground|playground|forest|natural|mountain')) AS p_outdoor,
          count(*) FILTER (WHERE regexp_matches(coalesce(cat,''), 'restaurant|food|store|shop|retail|salon|bar|cafe|grocery|market|bakery')) AS p_retail
        FROM p JOIN tr t ON ST_Intersects(p.g, t.g4)
        GROUP BY t.GEOID
    """).df()
    print(f"  [{region}] places {time.time()-t0:.0f}s", flush=True)

    infra = con.sql(f"""
        SELECT t.GEOID, count(*) AS inf_n,
          count(*) FILTER (WHERE i.class ILIKE '%bus%') AS inf_bus,
          count(*) FILTER (WHERE i.subtype = 'airport' OR i.class ILIKE '%airport%' OR i.class ILIKE '%runway%' OR i.class ILIKE '%aerodrome%') AS inf_air
        FROM '{ref(region, 'overture-infrastructure.parquet')}' i JOIN tr t
          ON ST_Intersects(ST_Centroid(i.geometry::GEOMETRY), t.g4)
        GROUP BY t.GEOID
    """).df()

    acs = con.sql(f"SELECT * EXCLUDE (geometry) FROM '{ref(region, 'census-acs-housing.parquet')}'").df()
    acs = acs[[c for c in acs.columns if c == "GEOID" or pd.api.types.is_numeric_dtype(acs[c])]]
    acs = acs.rename(columns={c: f"acs_{c}" for c in acs.columns if c != "GEOID"})
    base = con.sql("SELECT GEOID, area_m2, perim_m FROM tr_band").df()

    df = ss.merge(base, on="GEOID", how="left")
    for part in [roads, *band_aggs, unf, rail, bld, poi, infra, acs]:
        part = part.copy()
        part["GEOID"] = part["GEOID"].astype(str)
        df = df.merge(part, on="GEOID", how="left")
    num = [c for c in df.columns if c not in ("GEOID", "p_conf_mean") and pd.api.types.is_numeric_dtype(df[c])]
    df[num] = df[num].fillna(0)
    df.insert(1, "region", region)
    OUT.mkdir(exist_ok=True)
    df.to_parquet(OUT / f"{region}-features.parquet", index=False)
    print(f"{region}: {len(df)} tracts x {df.shape[1]} cols in {time.time()-t0:.0f}s", flush=True)
    return df


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
