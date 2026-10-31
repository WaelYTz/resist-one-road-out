# Positional accuracy of Overture fire_department places vs OSM fire_station buildings (precise footprints)
import sys; sys.path.insert(0, "src")
import duckdb, numpy as np, pandas as pd
from scipy.spatial import cKDTree
from features import ref, to5070
con = duckdb.connect(); con.sql("LOAD spatial")
R = ["eastern-ok","maricopa-az","northern-ca","south-central-tx"]
S = pd.read_parquet("research/pois/cache/firegeo_sites.parquet")
B = []
for r in R:
    b = con.sql(f"""SELECT ST_X(c) x, ST_Y(c) y FROM (SELECT ST_Transform(ST_Centroid(geometry::GEOMETRY),'EPSG:4326','EPSG:5070',always_xy:=true) c
                  FROM '{ref(r,'overture-buildings.parquet')}' WHERE class='fire_station')""").df(); b["region"] = r; B.append(b)
B = pd.concat(B)
cat = S[(S.kind == "cat") & S.region.isin(R)]
d = cKDTree(cat[["x","y"]].values).query(B[["x","y"]].values)[0]
print("OSM fire_station buildings", len(B))
print("dist to nearest category place quantiles (m):", np.quantile(d, [.1,.25,.5,.75,.9]).round(0))
print("share within 100/250/1000/3000 m:", [(d <= t).mean().round(3) for t in (100, 250, 1000, 3000)])
# reverse: category places -> nearest OSM fire_station building, only where a building is within 5 km
d2 = cKDTree(B[["x","y"]].values).query(cat[["x","y"]].values)[0]
print("category places", len(cat), "nearest fire_station bldg quantiles (m):", np.quantile(d2, [.1,.25,.5,.75,.9]).round(0))
print("share of category places within 100/250/1000 m of an OSM fire_station bldg:", [(d2 <= t).mean().round(3) for t in (100, 250, 1000)])
# among buildings with category place between 250 m and 3 km: same tract or not?
# misfiled-place evidence rate among OSM stations missing from the category (to estimate the invisible share)
con.sql("SELECT 1")
P = []
sys.path.insert(0, "src")
from pois2 import FIRE_STRICT, FIRE_NOT, FIRE_CATS
for r in R:
    p = con.sql(f"""WITH p AS (SELECT {to5070()}::GEOMETRY g, coalesce(categories."primary",'') cat, coalesce(categories.alternate,[]) alt,
                      lower(coalesce(names."primary",'')) nm FROM '{ref(r,'overture-pois.parquet')}')
        SELECT ST_X(g) x, ST_Y(g) y FROM p WHERE cat <> 'fire_department' AND ((cat IN {FIRE_CATS} AND regexp_matches(nm,'{FIRE_STRICT}') AND NOT regexp_matches(nm,'{FIRE_NOT}'))
           OR (list_contains(alt,'fire_department') AND regexp_matches(nm,'{FIRE_STRICT}')))""").df(); P.append(p)
P = pd.concat(P)
dm = cKDTree(P[["x","y"]].values).query(B[["x","y"]].values)[0]
unl = d > 250
print("OSM stations unlisted (no cat place within 250 m):", unl.sum(), " with misfiled place within 250 m:", (dm[unl] <= 250).mean().round(3),
      " listed ones with misfiled within 250 m:", (dm[~unl] <= 250).mean().round(3))
print("misfiled places", len(P))
