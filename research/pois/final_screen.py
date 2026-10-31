import sys; from pathlib import Path
sys.path.insert(0, "research"); sys.path.insert(0, "research/pois")
import numpy as np, pandas as pd, types
from sklearn.linear_model import LogisticRegression
from screen import ctx, screen
from evval import EvVal
import holdout; holdout.CACHE = Path("research/pois/cache")
from holdout import Holdout
import feats
C = ctx(); D = C.D; F = C.F
out = pd.read_parquet("research/pois/candidates.parquet")
Xs = np.c_[C.X, np.log1p(D.pop_total.fillna(0)), np.log1p(D.aland_km2.fillna(0).clip(lower=0)), np.log1p(D.pop_dens.fillna(0))]
C2 = types.SimpleNamespace(**vars(C)); C2.X = Xs
R = out.fire_hole_inc.values
rows = []
for c in out.columns[1:]:
    z = out[c].values.astype(float)
    if c.startswith("fire"):
        a, b = screen(C2, z, c, R), screen(C2, z, c, 2 * R)
    else:
        a, b = screen(C2, z, c, 0.05 * z), screen(C2, z, c, 0.10 * z)
    rows.append(dict(name=c, n=a["n_nonzero"], orth=a["orth_share"], m14_nz=a["m14_mean_nz"], gain_c1=a["gain_rmse"], gain_c2=b["gain_rmse"]))
print(pd.DataFrame(rows).to_string())
# holdout of the joint hole score (logistic fitted on EVIDENCE labels, applied to features from the remaining sites)
Gc = pd.read_parquet("research/pois/cache/geo_cat.parquet"); E = EvVal(C)
def geo_mat(G, near):
    return np.column_stack([np.log1p(G.far3_n), (G.anc_any_far > 0) * 1.0, (G.anc_po_far > 0) * 1.0, (G.anc_th_far > 0) * 1.0,
                            np.log(G.bw_dkm + 0.1), (G.anc_th_n > 0) * 1.0, (G.anc_po_n > 0) * 1.0, np.log(near + 0.1),
                            (D.p_police > 0).values * 1.0, np.log1p(G.far5_max)]).astype(float)
Zc = geo_mat(Gc, D.fire_near_km.values); mu, sd = Zc[E.el].mean(0), Zc[E.el].std(0)
mg = LogisticRegression(max_iter=3000, C=10).fit(((Zc - mu) / sd)[E.el], E.y)   # geometry-only score
H = Holdout("fire")
def joint(H, rem):
    G = feats.geo_feats(H.sx[rem], H.sy[rem])
    near = Holdout.near_km(H, rem)
    return mg.decision_function((geo_mat(G, near) - mu) / sd)
pd.set_option("display.width", 200)
print(H.evaluate({"joint_hole": joint, "far_pop": Holdout.far_pop}, seeds=6).round(5).to_string())
