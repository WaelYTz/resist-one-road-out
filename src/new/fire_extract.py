"""Extract per-region point tables for the fire candidates (permitted Overture data + tract polygons only).

Reads data/reference/<region>/<region>-overture-pois.parquet, data/reference/<region>/<region>-overture-buildings.parquet
and data/strata/<region>/<region>-census-tracts.parquet. Writes to WORK_DIR (default features/new/work/fire):
pts_<region>.parquet (POIs), fbld_<region>.parquet (fire_station or fire-named buildings), bgrid_<region>.parquet
(building counts per 250 m cell, from bbox centres), tracts_<region>.parquet (GEOID + WKB in EPSG:5070).
Usage: python -I src/new/fire_extract.py REGION [WORK_DIR]     (< 5 s per region)
"""
import sys, time, duckdb
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
R = sys.argv[1]
BASE = (ROOT / "data").as_posix()
OUT_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "features" / "new" / "work" / "fire"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT = OUT_DIR.as_posix()
sys.path.insert(0, str(ROOT / "src"))
from pois2 import FIRE_STRICT, FIRE_NOT, FIRE_CATS  # same strict rules as the model's fire_gap1b
t0 = time.time()
con = duckdb.connect(); con.sql("LOAD spatial; SET memory_limit='2500MB'; SET threads=4;")
T5070 = "ST_Transform(geometry, 'EPSG:4326', 'EPSG:5070', always_xy := true)"
P = f"{BASE}/reference/{R}/{R}-overture-pois.parquet"
B = f"{BASE}/reference/{R}/{R}-overture-buildings.parquet"
TR = f"{BASE}/strata/{R}/{R}-census-tracts.parquet"
con.sql(f"""COPY (SELECT GEOID, ST_AsWKB({T5070}) AS wkb FROM '{TR}') TO '{OUT}/tracts_{R}.parquet' (FORMAT parquet)""")
con.sql(f"""
CREATE TABLE p AS SELECT
  ST_X(ST_Centroid({T5070})) AS x, ST_Y(ST_Centroid({T5070})) AS y,
  coalesce(categories."primary", '') AS cat, coalesce(categories.alternate, []) AS alt,
  lower(coalesce(names."primary", '')) AS nm,
  lower(trim(coalesce(addresses[1].locality, ''))) AS loc,
  coalesce(addresses[1].postcode, '') AS pc,
  coalesce(confidence, 0) AS conf
FROM '{P}'""")
con.sql(f"""ALTER TABLE p ADD COLUMN fire_listed BOOLEAN; UPDATE p SET fire_listed = (cat = 'fire_department');
ALTER TABLE p ADD COLUMN fire_mis BOOLEAN;
UPDATE p SET fire_mis = (cat <> 'fire_department' AND regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}')
   AND (cat IN {FIRE_CATS} OR list_contains(alt, 'fire_department')));""")
con.sql(f"COPY (SELECT x, y, cat, nm, loc, pc, conf, fire_listed, fire_mis, list_contains(alt, 'fire_department') AS fire_alt FROM p) TO '{OUT}/pts_{R}.parquet' (FORMAT parquet)")
# fire_station buildings or fire-named buildings (strict rule)
con.sql(f"""COPY (
  SELECT ST_X(ST_Centroid({T5070})) AS x, ST_Y(ST_Centroid({T5070})) AS y, class, lower(coalesce(names."primary", '')) AS nm
  FROM '{B}'
  WHERE class = 'fire_station' OR (names."primary" IS NOT NULL AND regexp_matches(lower(names."primary"), '{FIRE_STRICT}')
        AND NOT regexp_matches(lower(names."primary"), '{FIRE_NOT}'))
) TO '{OUT}/fbld_{R}.parquet' (FORMAT parquet)""")
# building grid (250 m) from bbox centres projected: project the centre point only
con.sql(f"""COPY (
  WITH c AS (SELECT ST_Transform(ST_Point((bbox.xmin + bbox.xmax) / 2, (bbox.ymin + bbox.ymax) / 2), 'EPSG:4326', 'EPSG:5070', always_xy := true) AS g
             FROM '{B}')
  SELECT floor(ST_X(g) / 250)::BIGINT AS gx, floor(ST_Y(g) / 250)::BIGINT AS gy, count(*) AS nb FROM c GROUP BY 1, 2
) TO '{OUT}/bgrid_{R}.parquet' (FORMAT parquet)""")
n = con.sql(f"SELECT count(*) FROM '{OUT}/pts_{R}.parquet'").fetchone()[0]
nf = con.sql(f"SELECT count(*) FROM '{OUT}/fbld_{R}.parquet'").fetchone()[0]
ng = con.sql(f"SELECT count(*), sum(nb) FROM '{OUT}/bgrid_{R}.parquet'").fetchone()
print(f"{R}: pois {n}, fire buildings {nf}, grid cells {ng[0]} buildings {ng[1]}, {time.time()-t0:.0f}s", flush=True)
