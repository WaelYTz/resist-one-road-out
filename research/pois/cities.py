import duckdb, pandas as pd
con = duckdb.connect(); con.sql("LOAD spatial")
R = ["eastern-ok","maricopa-az","northern-ca","south-central-tx"]
src = "[" + ",".join(f"'data/reference/{r}/{r}-overture-pois.parquet'" for r in R) + "]"
con.sql(f"CREATE TABLE f AS SELECT names.primary AS nm, addresses[1].locality AS loc, addresses[1].region AS st, geometry g, confidence conf, sources[1].dataset ds FROM read_parquet({src}) WHERE categories.primary='fire_department'")
print(con.sql("SELECT ds, count(*) FROM f GROUP BY 1").fetchall())
print(con.sql("SELECT loc, st, count(*) n FROM f GROUP BY ALL ORDER BY n DESC LIMIT 25").df().to_string())
for city in ["San Antonio","Phoenix","Tulsa","Austin","Mesa","Redding"]:
    df = con.sql(f"SELECT nm, conf, ds FROM f WHERE loc = '{city}' ORDER BY nm").df()
    print(city, len(df)); print(df.head(70).to_string())
