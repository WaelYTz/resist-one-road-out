"""Refined facility evidence from Overture places + buildings (permitted data only).

Evidence that a reference facility (fire station / EMS station / K-12 school) exists in a tract while the
official Overture category query misses it: a place whose NAME says so, filed under a category that is
plausible for a mis-filed facility (not food, retail, extinguisher companies, preschools, driving schools...).

Usage: python src/pois2.py [region ...] -> features/<region>-pois2.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import DATA, OUT, REGIONS, SCHOOLS, ref  # noqa: E402

FIRE_STRICT = (r"(volunteer fire|fire (department|dept|station|district|rescue|company|hall|house|protection district|authority)"
               r"|\bvfd\b|\bv\.f\.d|fire\s*&\s*rescue|fire and rescue|firestation|fire stn|\bfd station|engine company|bomberos)")
FIRE_NOT = r"(extinguisher|sprinkler|alarm|equipment|systems|safety|supply|subs\b|grill|pizza|bbq|museum|union|local \d|training|academy|marshal)"
FIRE_CATS = ("('fire_protection_service','community_services_non_profits','central_government_office',"
             "'public_service_and_government','police_department','ambulance_and_ems_services','emergency_service',"
             "'government_services','town_hall','community_center','social_service_organizations')")
EMS_STRICT = r"(\bems\b|ambulance|emergency medical service|paramedic|rescue squad|medic \d|\bmedic\b station)"
EMS_NOT = r"(billing|supply|training|academy|school|transport service|wheelchair|non-emergency)"
SCHOOL_STRICT = (r"(elementary|middle school|high school|junior high|intermediate school|primary school|\bk-?8\b|\bk-?12\b"
                 r"|early college|\bisd\b.*(school|campus)|charter school|preparatory academy|\bprep\b|leadership academy"
                 r"|\bh\.?s\.?$|\bel\.?$|\bms$|\bes$)")
SCHOOL_NOT = (r"(pre-?school|pre-?k\b|day ?care|child ?care|driving|martial|karate|dance|music|beauty|cosmetology|barber|"
              r"swim|gym|fitness|tutor|ballet|art school|truck|flight|nursing|massage|cdl|baseball|football field|stadium|"
              r"booster|pta\b|alumni|transportation|bus barn|maintenance|administration|district office|board of education)")
SCHOOL_CATS = ("('education','community_services_non_profits','religious_school','specialty_school','college_university',"
               "'public_service_and_government','central_government_office','school_district_offices','charter_school',"
               "'educational_services','elementary_school','middle_school','high_school')")


def build(region: str) -> pd.DataFrame:
    t0 = time.time()
    con = duckdb.connect()
    try:
        con.sql("LOAD spatial;")
    except duckdb.Error:
        con.sql("INSTALL spatial; LOAD spatial;")
    ss = pd.read_csv(ref(region, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    tp = (DATA / "strata" / region / f"{region}-census-tracts.parquet").as_posix()
    con.sql(f"CREATE TABLE tr AS SELECT GEOID, geometry::GEOMETRY AS g4 FROM '{tp}'")
    con.sql(f"""
        CREATE TABLE p AS
        SELECT geometry::GEOMETRY AS g, coalesce(categories."primary", '') AS cat,
               coalesce(categories.alternate, []) AS alt, coalesce(confidence, 0) AS conf,
               lower(coalesce(names."primary", '')) AS nm
        FROM '{ref(region, 'overture-pois.parquet')}'
    """)
    df = con.sql(f"""
        SELECT t.GEOID,
          count(*) FILTER (WHERE cat = 'fire_department') AS f_cat,
          count(*) FILTER (WHERE cat = 'fire_department' AND regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}')) AS f_cat_named,
          count(*) FILTER (WHERE cat <> 'fire_department' AND cat IN {FIRE_CATS} AND regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}')) AS f_mis,
          count(*) FILTER (WHERE cat <> 'fire_department' AND list_contains(alt, 'fire_department') AND regexp_matches(nm, '{FIRE_STRICT}')) AS f_mis_alt,
          count(*) FILTER (WHERE cat = 'ambulance_and_ems_services') AS e_cat,
          count(*) FILTER (WHERE cat <> 'ambulance_and_ems_services' AND regexp_matches(nm, '{EMS_STRICT}') AND NOT regexp_matches(nm, '{EMS_NOT}') AND cat NOT IN ('hospital','emergency_room','urgent_care_clinic')) AS e_mis,
          count(*) FILTER (WHERE cat = 'fire_department' AND list_contains(alt, 'ambulance_and_ems_services')) AS e_fire_alt,
          count(*) FILTER (WHERE cat IN {SCHOOLS}) AS s_cat,
          count(*) FILTER (WHERE cat IN {SCHOOLS} AND regexp_matches(nm, '{SCHOOL_STRICT}')) AS s_cat_named,
          count(*) FILTER (WHERE cat NOT IN {SCHOOLS} AND (cat IN {SCHOOL_CATS} OR cat = '') AND regexp_matches(nm, '{SCHOOL_STRICT}') AND NOT regexp_matches(nm, '{SCHOOL_NOT}')) AS s_mis,
          count(*) FILTER (WHERE cat IN ('preschool','day_care_preschool','child_care_and_day_care')) AS s_preschool,
          count(*) FILTER (WHERE cat IN {SCHOOLS} AND regexp_matches(nm, '{SCHOOL_NOT}')) AS s_cat_junk,
          count(*) FILTER (WHERE conf >= 0.7) AS p_conf70,
          count(*) FILTER (WHERE cat IN ('hospital','urgent_care_clinic','emergency_room')) AS p_med
        FROM p JOIN tr t ON ST_Intersects(p.g, t.g4)
        GROUP BY t.GEOID
    """).df()
    bld = con.sql(f"""
        WITH b AS (
          SELECT ST_Centroid(geometry::GEOMETRY) AS c, class, subtype, lower(coalesce(names."primary", '')) AS nm
          FROM '{ref(region, 'overture-buildings.parquet')}'
          WHERE class IN ('fire_station','school') OR subtype IN ('education','service') OR names."primary" IS NOT NULL
        )
        SELECT t.GEOID,
          count(*) FILTER (WHERE class = 'fire_station' OR (regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}'))) AS bf_fire,
          count(*) FILTER (WHERE class = 'school' AND (regexp_matches(nm, '{SCHOOL_STRICT}') OR nm = '')) AS bf_school,
          count(*) FILTER (WHERE regexp_matches(nm, '{SCHOOL_STRICT}') AND NOT regexp_matches(nm, '{SCHOOL_NOT}')) AS bf_school_named
        FROM b JOIN tr t ON ST_Intersects(b.c, t.g4)
        GROUP BY t.GEOID
    """).df()
    out = ss.merge(df, on="GEOID", how="left").merge(bld, on="GEOID", how="left").fillna(0)
    out.to_parquet(OUT / f"{region}-pois2.parquet", index=False)
    print(f"{region}: pois2 {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
