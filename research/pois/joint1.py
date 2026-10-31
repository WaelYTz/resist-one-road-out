import sys; sys.path.insert(0, "research"); sys.path.insert(0, "research/pois")
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from screen import ctx, screen
from evval import EvVal, _cv
C = ctx(); D = C.D; F = C.F
Gc = pd.read_parquet("research/pois/cache/geo_cat.parquet")
E = EvVal(C)
cols = {"log_far3_n": np.log1p(Gc.far3_n), "anc_any_far": (Gc.anc_any_far > 0) * 1.0, "anc_po_far": (Gc.anc_po_far > 0) * 1.0,
        "anc_th_far": (Gc.anc_th_far > 0) * 1.0, "bw_dkm": np.log(Gc.bw_dkm + 0.1), "anc_th_n": (Gc.anc_th_n > 0) * 1.0,
        "anc_po_n": (Gc.anc_po_n > 0) * 1.0, "log_near": np.log(D.fire_near_km + 0.1), "police": (D.p_police > 0) * 1.0,
        "log_far5_max": np.log1p(Gc.far5_max)}
Z = np.column_stack([np.asarray(v, float) for v in cols.values()])
Zs = (Z - Z[E.el].mean(0)) / Z[E.el].std(0)
res = []
for s in range(3):
    llb, brb = _cv(E.base, E.y, s); llc, brc = _cv(np.c_[E.base, Zs[E.el]], E.y, s)
    res.append((llc - llb, brb - brc))
res = np.array(res).mean(0); share = E.el.sum() / C.sc.sum()
print("JOINT evval dll %.5f dbrier %.5f mse_hint %.2e" % (res[0], res[1], res[1] * 0.17**2 * share))
# fit on all eligible: full vs baseline probabilities; apply to all tracts
B = np.c_[np.log1p(D.pop_total.fillna(0)), np.log1p(D.aland_km2.fillna(0).clip(lower=0)), D.rural.fillna(0), pd.get_dummies(D.region).values.astype(float)]
mf = LogisticRegression(max_iter=3000, C=10).fit(np.c_[B, Zs][E.el], E.y)
mb = LogisticRegression(max_iter=3000, C=10).fit(B[E.el], E.y)
pf = mf.predict_proba(np.c_[B, Zs])[:, 1]; pb = mb.predict_proba(B)[:, 1]
print(dict(zip(cols, mf.coef_[0][-len(cols):].round(2))))
ev = ((D.f_mis + D.f_mis_alt + D.bf_fire) > 0).values
elig = (D.f_cat.values == 0) & ~ev & (F.water_only.values == 0)
Dn = F["D_conc"].values
dFac = np.where(D.s_cat.values > 0, 0.5, 1.0)
w = dFac / 2 / (2 + Dn)
z_inc = np.where(elig, w * (pf - pb), 0.0)
z_full = np.where(elig, w * pf, 0.0)
np.save("research/pois/cache/z_hole_inc.npy", z_inc); np.save("research/pois/cache/z_hole_full.npy", z_full)
sc = C.sc
print("pf on eligible no-ev: mean %.3f, p90 %.3f, max %.3f" % (pf[elig & sc].mean(), np.quantile(pf[elig & sc], .9), pf[elig & sc].max()))
for cc in (1.0, 2.0):
    print(cc, "inc:", screen(C, z_inc, "hole_inc", cc * z_inc))
    print(cc, "full:", screen(C, z_full, "hole_full", cc * z_full))
# stricter span: add log pop, log area, log density
Xs = np.c_[C.X, np.log1p(D.pop_total.fillna(0)), np.log1p(D.aland_km2.fillna(0).clip(lower=0)), np.log1p(D.pop_dens.fillna(0))]
import types; C2 = types.SimpleNamespace(**vars(C)); C2.X = Xs
for cc in (1.0, 2.0):
    print("strict span", cc, screen(C2, z_inc, "hole_inc", cc * z_inc))
print("fire_far_pop", screen(C, F.fire_far_pop.values, "fire_far_pop"), screen(C2, F.fire_far_pop.values, "ffp_strict"))
