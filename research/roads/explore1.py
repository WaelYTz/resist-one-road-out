"""Explore: Overture segments with highway-like names/refs but no SIG2 signed route (idea a)."""
import sys, duckdb
sys.path.insert(0, "src")
from features import ref, to5070
from routes2 import RT2_SQL
pd_opts = None
import pandas as pd
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
HWY = r"(?i)(\b(state|st\.?)\s*(highway|hwy|route|rte|road)\b|\bsh[ -]?\d|\bsr[ -]?\d|\bus[ -]?(hwy|highway|route|rte)?[ -]?\d|\bu\.s\.|\binterstate\b|\bi[ -]\d|\bhwy\b|\bhighway\b|\b(ok|az|ca|tx)[ -]\d|\bloop \d|\bspur \d|\bstate loop\b)"
con = duckdb.connect(); con.sql("LOAD spatial")
for reg in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]:
    p = ref(reg, "overture-roads.parquet")
    con.sql(f"""CREATE OR REPLACE TABLE s AS SELECT class, subclass, names."primary" AS nm,
        ({RT2_SQL}) AS rt2, routes, ST_Length({to5070()}) / 1000 AS km FROM '{p}'""")
    print("=====", reg)
    print(con.sql(f"""SELECT rt2, class, round(sum(km),1) km, count(*) n,
        round(sum(km) FILTER (WHERE regexp_matches(coalesce(nm,''), '{HWY}')),1) AS km_hwyname
        FROM s GROUP BY 1,2 ORDER BY 1,2""").df().to_string())
    print(con.sql(f"""SELECT nm, class, rt2, round(sum(km),1) km, count(*) n FROM s
        WHERE rt2 <> 'SIG2' AND regexp_matches(coalesce(nm,''), '{HWY}')
        GROUP BY 1,2,3 ORDER BY km DESC LIMIT 40""").df().to_string())
    # route entries with null network
    print(con.sql("""SELECT r.network IS NULL AS nonet, count(*) n FROM (SELECT unnest(routes) r FROM s) GROUP BY 1""").df())
