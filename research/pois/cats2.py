import duckdb
con = duckdb.connect()
R = ["eastern-ok","maricopa-az","northern-ca","south-central-tx"]
src = "[" + ",".join(f"'data/reference/{r}/{r}-overture-pois.parquet'" for r in R) + "]"
con.sql(f"CREATE VIEW p AS SELECT categories.primary AS cat, categories.alternate AS alt, lower(coalesce(names.primary,'')) AS nm, confidence AS conf, basic_category AS bc, taxonomy.primary AS tp, taxonomy.hierarchy AS th, operating_status os FROM read_parquet({src})")
print(con.sql("SELECT count(*) FILTER (WHERE bc IS NOT NULL), count(*) FILTER (WHERE tp IS NOT NULL) FROM p").fetchall())
print(con.sql("SELECT bc, tp, cat, count(*) n FROM p WHERE bc ILIKE '%fire%' OR tp ILIKE '%fire%' OR cat='fire_department' GROUP BY ALL ORDER BY n DESC LIMIT 30").df().to_string())
print(con.sql("SELECT bc, tp, cat, count(*) n FROM p WHERE bc ILIKE '%school%' OR tp ILIKE '%school%' GROUP BY ALL ORDER BY n DESC LIMIT 50").df().to_string())
print(con.sql("SELECT os, count(*) FROM p GROUP BY 1").fetchall())
print(con.sql("SELECT os, count(*) FROM p WHERE cat='fire_department' GROUP BY 1").fetchall())
