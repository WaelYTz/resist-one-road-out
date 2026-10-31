"""Named-class link km per tract (Overture class motorway/trunk/primary/secondary with subclass = 'link').

TIGER S1100/S1200 contain no ramps (ramps are S1630) while Overture files ramps under the parent class, so the
observed length includes them. Hypothesis to probe: observed length without links.
Usage: python src/links.py [region ...] -> features/<region>-links.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import DATA, NAMED, OUT, REGIONS, ref, to5070  # noqa: E402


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
    con.sql(f"""CREATE TABLE ln AS SELECT {to5070()}::GEOMETRY AS g FROM '{ref(region, 'overture-roads.parquet')}'
                WHERE class IN {NAMED} AND subclass = 'link'""")
    df = con.sql("""
        SELECT t.GEOID, sum(ST_Length(ST_Intersection(l.g, t.g))) / 1000.0 AS rd_km_named_link
        FROM ln l JOIN tr t ON ST_Intersects(l.g, t.g) GROUP BY t.GEOID""").df()
    out = ss.merge(df, on="GEOID", how="left").fillna(0)
    out.to_parquet(OUT / f"{region}-links.parquet", index=False)
    print(f"{region}: links {time.time()-t0:.0f}s", flush=True)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:] or REGIONS:
        build(r)
