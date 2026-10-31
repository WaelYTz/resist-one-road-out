import sys; sys.path.insert(0, "research"); sys.path.insert(0, "research/pois")
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from screen import ctx
from evval import EvVal
C = ctx(); D = C.D
Gc = pd.read_parquet("research/pois/cache/geo_cat.parquet")
E = EvVal(C)
ar = D.aland_km2.fillna(0).clip(lower=0.01)
base = {"lpop": np.log1p(D.pop_total.fillna(0)), "larea": np.log1p(ar), "rural": D.rural.fillna(0),
        "reg": D.region.astype("category").cat.codes}
geo = {"lfar3": np.log1p(Gc.far3_n), "lfar5": np.log1p(Gc.far5_n), "bw": np.log(Gc.bw_dkm + .1), "near": np.log(D.fire_near_km + .1),
       "far5max": np.log1p(Gc.far5_max), "anc_any_far": Gc.anc_any_far, "anc_po_far": Gc.anc_po_far, "anc_th_far": Gc.anc_th_far,
       "anc_po": Gc.anc_po_n, "anc_th": Gc.anc_th_n, "anc_any": Gc.anc_any_n, "police": D.p_police}
dens = {"lpn": np.log1p(D.p_n.fillna(0)), "lpn_area": np.log1p(D.p_n.fillna(0) / ar), "meta_sh": D.p_src_meta / D.p_n.clip(lower=1),
        "lbn": np.log1p(D.b_n.fillna(0)), "s_cat": D.s_cat, "e_cat": D.e_cat, "lhu": np.log1p(D.acs_housing_units.fillna(0)),
        "pct_urban": D.pct_urban.fillna(0)}
def cv(X, y, model, seeds=3):
    out = []
    for s in range(seeds):
        p = np.zeros(len(y))
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=s).split(X, y):
            p[te] = model().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
        p = np.clip(p, 1e-6, 1 - 1e-6)
        out.append(((p - y) ** 2).mean())
    return np.mean(out)
y = E.y; el = E.el; share = el.sum() / C.sc.sum()
mk = lambda d: np.column_stack([np.asarray(v, float) for v in d.values()])[el]
gb = lambda: HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40, l2_regularization=1.0)
b0 = cv(mk(base), y, gb)
for name, d in [("base+geo", {**base, **geo}), ("base+dens", {**base, **dens}), ("base+geo+dens", {**base, **geo, **dens})]:
    b = cv(mk(d), y, gb)
    print(f"GBM {name}: dbrier {b0 - b:.5f}  mse_hint {(b0 - b) * 0.17**2 * share:.2e}")
