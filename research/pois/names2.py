import duckdb, sys
sys.path.insert(0, "src")
from pois2 import FIRE_STRICT, FIRE_NOT, FIRE_CATS
con = duckdb.connect()
R = ["eastern-ok","maricopa-az","northern-ca","south-central-tx"]
src = "[" + ",".join(f"'data/reference/{r}/{r}-overture-pois.parquet'" for r in R) + "]"
con.sql(f"CREATE VIEW p AS SELECT categories.primary AS cat, categories.alternate AS alt, lower(coalesce(names.primary,'')) AS nm FROM read_parquet({src})")
print("strict-fire names outside FIRE_CATS and not fire_department:")
print(con.sql(f"SELECT cat, count(*) n, any_value(nm) ex FROM p WHERE cat <> 'fire_department' AND cat NOT IN {FIRE_CATS} AND regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}') GROUP BY 1 ORDER BY 2 DESC LIMIT 40").df().to_string())
print(con.sql(f"SELECT cat, count(*) n, any_value(nm) ex FROM p WHERE regexp_matches(nm, 'public safety|safety complex|emergency services|municipal (building|complex|center)|city hall|town hall') GROUP BY 1 ORDER BY 2 DESC LIMIT 25").df().to_string())
rsrc = "[" + ",".join(f"'data/reference/{r}/{r}-overture-roads.parquet'" for r in R) + "]"
print(con.sql(f"""SELECT lower(names.primary) nm, count(*) n FROM read_parquet({rsrc})
  WHERE regexp_matches(lower(coalesce(names.primary,'')), '(fire ?(station|house|hall|dept|department|tower)|firehouse|\bvfd\b)') GROUP BY 1 ORDER BY 2 DESC LIMIT 30""").df().to_string())
print(con.sql(f"""SELECT count(*) FROM read_parquet({rsrc}) WHERE regexp_matches(lower(coalesce(names.primary,'')), '(fire ?(station|house|hall|dept|department|tower)|firehouse|\bvfd\b)')""").fetchall())
