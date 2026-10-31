"""Run-length-filtered boundary coverage (survey lead: HHYurdagul keeps connected tract-edge runs > 232 m).
Same logic as src/bcov.py (boundary length within W m of signed roads, n_sig >= k), but the connected pieces are
kept at several minimum lengths. Output research/roads/bcov_run.parquet with
  bw{W}_k{k}_L{L} = km of boundary pieces >= L m within W m of signed roads with n_sig >= k  (W 15/30, k 1/2, L 60/232/500/1000)
"""
import sys, time
from pathlib import Path
import duckdb, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from features import DATA, ref, to5070  # noqa
from routes2 import RT2_SQL  # noqa
from routes4 import REAL  # noqa

REG = sys.argv[1:] or ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]
LS = [60, 232, 500, 1000]
for reg in REG:
    t0 = time.time()
    con = duckdb.connect(); con.sql("LOAD spatial")
    tp = (DATA / "strata" / reg / f"{reg}-census-tracts.parquet").as_posix()
    con.sql(f"CREATE TABLE tr AS SELECT GEOID, ST_Boundary(g) AS bnd FROM (SELECT GEOID, {to5070()}::GEOMETRY AS g FROM '{tp}')")
    con.sql(f"""CREATE TABLE rs AS SELECT greatest(1, len(list_distinct([coalesce(r.network,'')||'|'||coalesce(r.ref,'')
                for r in routes if {REAL}]))) AS n_sig, {to5070()}::GEOMETRY AS g
                FROM '{ref(reg, 'overture-roads.parquet')}' WHERE len(coalesce(routes, [])) > 0 AND ({RT2_SQL}) = 'SIG2'""")
    out = pd.read_csv(ref(reg, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
    for W in (15, 30):
        for k in (1, 2):
            p = con.sql(f"""
                WITH near AS (SELECT t.GEOID, any_value(t.bnd) AS bnd, ST_Union_Agg(ST_Buffer(s.g, {W})) AS u
                              FROM rs s JOIN tr t ON ST_DWithin(s.g, t.bnd, {W}) WHERE s.n_sig >= {k} GROUP BY t.GEOID),
                pieces AS (SELECT GEOID, unnest(ST_Dump(ST_LineMerge(ST_Intersection(bnd, u)))).geom AS p FROM near)
                SELECT GEOID, ST_Length(p) AS L FROM pieces""").df()
            for L in LS:
                s = p[p.L >= L].groupby("GEOID").L.sum().div(1000).rename(f"bw{W}_k{k}_L{L}")
                out = out.merge(s, left_on="GEOID", right_index=True, how="left")
            print(f"  [{reg}] W{W} k{k} {time.time()-t0:.0f}s", flush=True)
    out.fillna(0).to_parquet(ROOT / "research" / "roads" / f"bcov_run_{reg}.parquet", index=False)
    print(reg, "done", round(time.time() - t0), "s", flush=True)
