"""Tune each candidate family to ~300-600 nonzero tracts (the support of the two calibration candidates) and screen.
Usage: python -I research/cbp/screen2.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base import *  # noqa

E = load_ext()
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
pn = E["n"].values.astype(float)
us = urban | special
ufa = (E.fa_1k - E.a_1k).values


def tune(f, target=420):
    """scale s so that gap(pn, s*f) is nonzero on ~target scored tracts"""
    lo, hi = 1e-6, 1e3
    for _ in range(60):
        s = np.sqrt(lo * hi)
        nz = int(((gap(pn, s * f) > 0) & sc).sum())
        lo, hi = (s, hi) if nz < target else (lo, s)
    return s


fam = {
    "emp1k": E.n_1k_empty.values, "emp2k": E.n_2k_empty.values, "empfa": E.fa_1k_empty.values,
    "ufa": ufa, "fa1k": E.fa_1k.values, "tall": E.fa_tall.values, "nrfa": E.fa_nr.values, "ci": E.n_ci.values,
    "n1k": E.n_1k.values, "a1k": E.a_1k.values,
}
rows, V = [], {}
for n, f in fam.items():
    s = tune(f)
    g = gap(pn, s * f)
    rows.append({**report(n, g * cw), "scale": s, "mean_nz_gap": float(g[sc & (g > 0)].mean()),
                 "urbsp_share": float(us[sc & (g > 0)].mean())})
    V[n] = custom_vector(F, X, y18, np.where(sc, g * cw, 0.0))
R = pd.DataFrame(rows)
print(R.to_string(index=False))
# correlations of the new parts (after removing measured directions)
names = list(V)
Nn = []
for n in names:
    x = V[n][keep]; b = np.linalg.lstsq(M, x, rcond=None)[0]; Nn.append(x - M @ b)
print(pd.DataFrame(np.corrcoef(np.array(Nn)), index=names, columns=names).round(2).to_string())
