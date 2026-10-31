import sys; from pathlib import Path
sys.path.insert(0, "research"); sys.path.insert(0, "research/pois")
import numpy as np, pandas as pd
import holdout
holdout.CACHE = Path("research/pois/cache")
from holdout import Holdout
import feats
H = Holdout("fire")
memo = {}
def G(H, rem):
    k = rem.tobytes()
    if k not in memo:
        memo.clear(); memo[k] = feats.geo_feats(H.sx[rem], H.sy[rem])
    return memo[k]
c = {
 "far_pop": Holdout.far_pop,
 "log_far3_n": lambda H, r: np.log1p(G(H, r).far3_n.values),
 "bw_dkm": lambda H, r: np.log(G(H, r).bw_dkm.values + 0.1),
 "far5_sh": lambda H, r: G(H, r).far5_sh.values,
 "anc_any_far": lambda H, r: (G(H, r).anc_any_far.values > 0).astype(float),
 "anc_po_far": lambda H, r: (G(H, r).anc_po_far.values > 0).astype(float),
 "anc_th_far": lambda H, r: (G(H, r).anc_th_far.values > 0).astype(float),
 "anc_th_n": lambda H, r: (G(H, r).anc_th_n.values > 0).astype(float),
 "anc_po_n": lambda H, r: (G(H, r).anc_po_n.values > 0).astype(float),
}
pd.set_option("display.width", 200)
print(H.evaluate(c, seeds=6).round(5).to_string())
