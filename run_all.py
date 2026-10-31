"""Rebuild every per-tract feature table from the challenge data, timing each step.

    python run_all.py                       # rebuild into features/ (what the submissions use)
    python run_all.py --out features_check  # rebuild into another folder and compare with features/

With --out the scripts write to that folder (env BB_FEATURES_DIR) and every table is compared column by column
with the committed run; the report lists the largest absolute difference per table. A submission is then rebuilt
from its frozen weights with src/make_submission.py (see docs/METHODOLOGY.md, section 9).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REGIONS = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]
# order matters: later steps read nothing from earlier ones except through src/data.py at fit time
STEPS = ["features", "bands", "pois2", "routes2", "routes4", "links", "bcov", "routes5", "fire3"]
TABLE = {"features": "features", "bands": "bands", "pois2": "pois2", "routes2": "routes3",
         "routes4": "routes4", "links": "links", "bcov": "bcov", "routes5": "routes5", "fire3": "fire3"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="write to this folder instead of features/ and compare")
    ap.add_argument("--regions", nargs="*", default=REGIONS)
    ap.add_argument("--steps", nargs="*", default=STEPS, help="resume: rerun only these steps (timings are merged)")
    a = ap.parse_args()
    env = dict(os.environ)
    out = ROOT / (a.out or "features")
    out.mkdir(parents=True, exist_ok=True)
    env["BB_FEATURES_DIR"] = str(out)
    timing = []
    for step in [s for s in STEPS if s in a.steps]:
        for r in a.regions:
            t0 = time.time()
            res = subprocess.run([sys.executable, "-I", str(ROOT / "src" / f"{step}.py"), r], env=env,
                                 capture_output=True, text=True)
            dt = time.time() - t0
            if res.returncode != 0:
                print(res.stdout[-2000:], res.stderr[-4000:])
                raise SystemExit(f"{step} {r} failed")
            timing.append((step, r, dt))
            print(f"{step:9s} {r:17s} {dt:7.1f} s", flush=True)
    t = pd.DataFrame(timing, columns=["step", "region", "seconds"])
    if (out / "_timing.csv").exists() and set(a.steps) != set(STEPS):        # resumed run: keep earlier steps' times
        old = pd.read_csv(out / "_timing.csv")
        t = pd.concat([old[~old.step.isin(a.steps)], t]).sort_values("step", key=lambda s: s.map(STEPS.index), kind="stable")
    print(f"total {t.seconds.sum() / 60:.1f} min")
    t.to_csv(out / "_timing.csv", index=False)
    if a.out and not (ROOT / "features").exists():
        print("no features/ folder to compare with: run `python run_all.py` once (or unzip the code package) first")
    elif a.out:
        rows = []
        for step in STEPS:
            for r in a.regions:
                f_new = out / f"{r}-{TABLE[step]}.parquet"
                f_old = ROOT / "features" / f"{r}-{TABLE[step]}.parquet"
                new, old = pd.read_parquet(f_new), pd.read_parquet(f_old)
                new, old = new.set_index("GEOID").sort_index(), old.set_index("GEOID").sort_index()
                cols = [c for c in old.columns if c in new.columns]
                num = [c for c in cols if pd.api.types.is_numeric_dtype(old[c])]
                d = (new[num].astype(float) - old[num].astype(float)).abs().max().max() if num else 0.0
                rows.append({"table": f"{r}-{TABLE[step]}", "rows_equal": new.index.equals(old.index),
                             "missing_cols": len(set(old.columns) - set(new.columns)), "max_abs_diff": d})
        rep = pd.DataFrame(rows)
        rep.to_csv(out / "_compare.csv", index=False)
        print(rep.to_string(index=False))
        # DuckDB sums lengths in parallel, so float sums can differ in the last bits between runs (~1e-8 km)
        mx = rep.max_abs_diff.fillna(0).max()
        ok = mx < 1e-6 and rep.rows_equal.all() and (rep.missing_cols == 0).all()
        print(f"IDENTICAL up to float summation order (max abs diff {mx:.2e})" if ok else "DIFFERENCES FOUND")


if __name__ == "__main__":
    main()
