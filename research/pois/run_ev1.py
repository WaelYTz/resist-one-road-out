import sys; sys.path.insert(0, "research"); sys.path.insert(0, "research/pois")
import numpy as np, pandas as pd
from screen import ctx
from evval import EvVal
import feats
C = ctx(); D = C.D
Gc = feats.geo_feats(*feats.sites("cat"))
assert len(Gc) == len(D)
E = EvVal(C)
print("label rate", E.y.mean().round(4), "eligible", E.el.sum())
pop = D.pop_total.fillna(0).values
c = {
 "fire_far_pop": C.F.fire_far_pop.values,
 "log_near_km": np.log(D.fire_near_km.values + 0.1),
 "bw_dkm": np.log(Gc.bw_dkm + 0.1),
 "log_far3_n": np.log1p(Gc.far3_n), "log_far5_n": np.log1p(Gc.far5_n), "log_far8_n": np.log1p(Gc.far8_n),
 "far5_sh": Gc.far5_sh, "log_far5_max": np.log1p(Gc.far5_max),
 "anc_po_far": (Gc.anc_po_far > 0).astype(float), "anc_th_far": (Gc.anc_th_far > 0).astype(float),
 "anc_any_far": (Gc.anc_any_far > 0).astype(float),
 "anc_po_n": (Gc.anc_po_n > 0).astype(float), "anc_th_n": (Gc.anc_th_n > 0).astype(float),
 "e_cat": (D.e_cat > 0).astype(float), "police": (D.p_police > 0).astype(float),
}
pd.set_option("display.width", 200)
R = E.evaluate(c, seeds=3)
print(R.round(5).to_string())
Gc.to_parquet("research/pois/cache/geo_cat.parquet")
