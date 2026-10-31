import sys; sys.path.insert(0, "research")
import numpy as np, pandas as pd
from screen import ctx
C = ctx(); D = C.D.copy(); D["yh"] = C.yh
d = D[C.sc & (C.F.water_only.values == 0)].copy()
d["ev"] = ((d.f_mis + d.f_mis_alt + d.bf_fire) > 0).astype(int)
d["evp"] = ((d.f_mis + d.f_mis_alt) > 0).astype(int)
z = d[d.f_cat == 0]
print("f_cat=0 tracts", len(z), "evidence rate", z.ev.mean().round(3), "place-evidence", z.evp.mean().round(3))
z["dkm"] = pd.cut(z.fire_near_km, [0, 1, 2, 3, 5, 8, 12, 100])
z["popc"] = pd.cut(z.pop_total, [-1, 1500, 3000, 5000, 1e6])
print(z.pivot_table(index="dkm", columns="popc", values="ev", aggfunc="mean").round(3))
print(z.pivot_table(index="dkm", columns="popc", values="ev", aggfunc="size"))
z["areac"] = pd.qcut(z.aland_km2, 5)
print(z.pivot_table(index="dkm", columns="areac", values="ev", aggfunc="mean").round(3))
print(z.pivot_table(index="dkm", columns="areac", values="yh", aggfunc="mean").round(3))
print(z.pivot_table(index="dkm", columns="areac", values="ev", aggfunc="size"))
