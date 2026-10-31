"""Fire-station geometry features (permitted data only: Overture places + tract polygons).

The organiser's notes (data/README.md) say fire stations carry the facility half of the POI gap. A tract's fire gap
is 1 when the reference lists a station inside it and Overture's `fire_department` places do not. Two mechanisms
that the per-tract counts in pois2.py cannot see:
  * positional mismatch: the same station geocoded on the other side of a boundary street lands in the neighbouring
    tract in Overture (f_out100 / f_out250: Overture fire places OUTSIDE the tract within 100 / 250 m of it);
  * coverage spacing: a populated tract whose nearest Overture fire place is far away probably has a station that
    Overture does not list (fire_near_km: tract centroid to the nearest Overture fire place, any tract).
Plus name evidence that FIRE_STRICT misses: Texas emergency services districts (f_esd) and places that list
fire_department only as an alternate category (f_alt_any).

Usage: python src/fire3.py [region ...] -> features/<region>-fire3.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import DATA, OUT, REGIONS, ref, to5070  # noqa: E402

ESD = r"(emergency services? district|\besd\b ?(#|no\.?)? ?\d)"
JUNK = ("('firework_retailer','tire_shop','gun_and_ammo','fireplace_service','restaurant','toy_store','shopping',"
        "'cannabis_dispensary','cannabis_clinic','casino','sporting_goods','shooting_range','gym','automotive_repair',"
        "'contractor','hvac_services','animal_rescue_service','animal_shelter','pet_services','church_cathedral',"
        "'religious_organization','charity_organization','professional_services','fire_protection_service')")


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
    con.sql("ALTER TABLE tr ADD COLUMN c GEOMETRY; UPDATE tr SET c = ST_PointOnSurface(g);")
    con.sql(f"""
        CREATE TABLE p AS
        SELECT {to5070()}::GEOMETRY AS g, coalesce(categories."primary", '') AS cat,
               coalesce(categories.alternate, []) AS alt, lower(coalesce(names."primary", '')) AS nm
        FROM '{ref(region, 'overture-pois.parquet')}'
        WHERE categories."primary" = 'fire_department'
           OR list_contains(coalesce(categories.alternate, []), 'fire_department')
           OR regexp_matches(lower(coalesce(names."primary", '')), '{ESD}')
    """)
    con.sql("CREATE TABLE f AS SELECT g FROM p WHERE cat = 'fire_department'")
    near = con.sql("""
        SELECT t.GEOID,
          count(*) FILTER (WHERE NOT ST_Intersects(t.g, f.g) AND ST_Distance(t.g, f.g) <= 100) AS f_out100,
          count(*) FILTER (WHERE NOT ST_Intersects(t.g, f.g) AND ST_Distance(t.g, f.g) <= 250) AS f_out250,
          count(*) FILTER (WHERE ST_Intersects(t.g, f.g) AND ST_Distance(ST_Boundary(t.g), f.g) <= 100) AS f_edge100
        FROM tr t JOIN f ON ST_DWithin(t.g, f.g, 250)
        GROUP BY t.GEOID
    """).df()
    dist = con.sql("""
        SELECT t.GEOID, min(ST_Distance(t.c, f.g)) / 1000.0 AS fire_near_km
        FROM tr t CROSS JOIN f GROUP BY t.GEOID
    """).df()
    ev = con.sql(f"""
        SELECT t.GEOID,
          count(*) FILTER (WHERE p.cat <> 'fire_department' AND regexp_matches(p.nm, '{ESD}')) AS f_esd,
          count(*) FILTER (WHERE p.cat <> 'fire_department' AND list_contains(p.alt, 'fire_department')
                           AND p.cat NOT IN {JUNK}) AS f_alt_any
        FROM p JOIN tr t ON ST_Intersects(p.g, t.g)
        GROUP BY t.GEOID
    """).df()
    out = ss.merge(near, on="GEOID", how="left").merge(ev, on="GEOID", how="left").fillna(0)
    out = out.merge(dist, on="GEOID", how="left")
    out["fire_near_km"] = out["fire_near_km"].fillna(out["fire_near_km"].max())
    out.to_parquet(OUT / f"{region}-fire3.parquet", index=False)
    print(f"{region}: fire3 {time.time() - t0:.0f}s, {len(out)} tracts, fire places {con.sql('SELECT count(*) FROM f').fetchone()[0]}",
          flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
