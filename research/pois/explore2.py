import sys; sys.path.insert(0, "research")
import numpy as np, pandas as pd
from screen import ctx, screen
C = ctx()
F, D = C.F, C.D
D = D.copy(); D["yh"] = C.yh; D["sc"] = C.sc
d = D[D.sc]
g = d.groupby("region")
print(g.size())
print(g.agg(f_cat_sum=("f_cat","sum"), f_pos=("f_cat", lambda s:(s>0).mean()), f_mis=("f_mis", lambda s:(s>0).mean()),
           bf_fire=("bf_fire", lambda s:(s>0).mean()), e_pos=("e_cat", lambda s:(s>0).mean()), s_pos=("s_cat", lambda s:(s>0).mean()),
           pop=("pop_total","sum"), area=("aland_km2","sum"), yh=("yh","mean")))
print(d.f_cat.value_counts().sort_index().head(10))
print("fire_near_km quantiles", d.fire_near_km.quantile([.1,.25,.5,.75,.9,.95]).round(2).tolist())
# m14 mean by f_cat==0 and evidence
d["ev"] = (d.f_mis + d.f_mis_alt + d.bf_fire) > 0
print(d.groupby([d.f_cat.clip(upper=3), "ev"]).yh.agg(["size","mean"]))
for c in ["fire0","fire_gap1b","fire_ev_gap","fac_struct","school0","estab_c30","fire_far_pop"]:
    print(c, (F.loc[C.sc, c] != 0).sum(), F.loc[C.sc, c].mean().round(4))
