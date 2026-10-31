"""Forward selection from a frozen model's feature set over every probed feature (fit.py's predicted public RMSE).

Adds the best feature while it gains at least min_gain, then lists features whose removal costs little.
--private: the objective is the expected PRIVATE RMSE (private_sim.py: predicted public RMSE plus the cost of fitting
each weight on the public 30%), and the drop pass removes every feature that does not pay for itself on private.
Usage: python -I src/greedy.py [min_gain] [base model name] [--private]    (defaults: 0.0003, m03_name_fire)
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit import probe_moments, solve  # noqa: E402
from lbcal import SCORED  # noqa: E402
from probes import feature_table  # noqa: E402
from private_sim import private_objective  # noqa: E402

PRIVATE = "--private" in sys.argv
args = [x for x in sys.argv[1:] if x != "--private"]
min_gain = float(args[0]) if len(args) > 0 else 0.0003
base_spec = args[1] if len(args) > 1 else "m03_name_fire"
BASE = json.loads((Path(__file__).resolve().parents[1] / "subs" / f"{base_spec}.json").read_text())["model"]
F = feature_table()
sc = F["region"].isin(SCORED).values
mom = probe_moments(F)


obj = private_objective(F, mom) if PRIVATE else None


def pred(feats):
    w, r = solve(F, mom, feats)
    return (obj(feats)[1] if PRIVATE else r), w


cur = list(BASE)
r0, _ = pred(cur)
print(f"base {base_spec}: {r0:.5f}" + (" (expected private)" if PRIVATE else ""))
pool = [f for f in mom if f not in cur and f in F and f not in ("const", "water_only")]
while pool:
    r_best, f_best = min((pred(cur + [f])[0], f) for f in pool)
    if r0 - r_best < min_gain:
        break
    cur.append(f_best)
    pool.remove(f_best)
    print(f"+ {f_best:16s} {r_best:.5f} (gain {r0 - r_best:.5f})")
    r0 = r_best
for f in [g for g in cur if not g.startswith("r_")]:
    r, _ = pred([g for g in cur if g != f])
    if r - r0 < min_gain / 3:
        print(f"  drop candidate {f}: {r - r0:+.5f}")
if PRIVATE:      # backward pass: drop the feature whose removal helps the private estimate most, while any does
    while True:
        r_best, f_best = min((pred([g for g in cur if g != f])[0], f) for f in cur if not f.startswith("r_"))
        if r_best >= r0:
            break
        cur.remove(f_best)
        print(f"- {f_best:16s} {r_best:.5f} (private gain {r0 - r_best:.5f})")
        r0 = r_best
r, w = pred(cur)
print(f"final {r:.5f}", " ".join(f"{f}={x:+.4f}" for f, x in zip(cur, w)))
