import sys, duckdb, pandas as pd
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "research" / "roads"))
pd.set_option("display.width", 250)
from features import ref, to5070
from routes2 import RT2_SQL
import importlib.util
src = open(ROOT / "research/roads/unsigned.py").read()
ns = {"__file__": str(ROOT / "research/roads/unsigned.py")}
exec(src.split("REG = ")[0], ns)
con = duckdb.connect(); con.sql("LOAD spatial")
for reg in sys.argv[1:]:
    con.sql(f"""CREATE OR REPLACE TABLE s0 AS SELECT class, coalesce(names."primary", '') AS nm, ({RT2_SQL}) AS rt2,
                ST_Length({to5070()})/1000 AS km FROM '{ref(reg, 'overture-roads.parquet')}' WHERE ({RT2_SQL}) <> 'SIG2'""")
    for cat, rx in [("front", ns["FRONT"]), ("cur", ns["DESIG"])]:
        q = f"""SELECT nm, class, round(sum(km),1) km, count(*) n FROM s0 WHERE regexp_matches(nm, '{rx}')
               {"AND NOT regexp_matches(nm, '" + ns['EXCL'] + "')" if cat == 'cur' else ''} GROUP BY 1,2 ORDER BY km DESC LIMIT 25"""
        print("==", reg, cat); print(con.sql(q).df().to_string())
