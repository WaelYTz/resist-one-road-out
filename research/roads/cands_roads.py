"""Build + screen road-gap candidates (research/roads). Output: candidates.parquet (GEOID + one column per candidate,
C.F row order) and screen_results.csv.

Each candidate is a hypothesis R_true ~ R1 (current reference R0 = T_conc_ctyte's: signed x concurrency + boundary
bands + OK tertiary county routes). z = implied composite change y(R1) - y(R0) with
  y = (T + BP)/3 if defined else BP/2,  BP = B + P ~ 2 x m14 where R0 is undefined, else 0.06 (typical).
r_hyp = z (mechanism exactly right and not yet absorbed by m14) -> gain_rmse is an upper bound.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research")); sys.path.insert(0, str(ROOT / "src"))
from screen import ctx, screen  # noqa
import cands  # noqa

C = ctx(); D = C.D; F = C.F
U = pd.read_parquet(ROOT / "research/roads/unsigned.parquet")
E = pd.read_parquet(ROOT / "research/roads/edge.parquet").drop(columns="region")
d = D[["GEOID"]].merge(U, on="GEOID", how="left").merge(E, on="GEOID", how="left").fillna(0)
assert (d.GEOID.values == F.GEOID.values).all()
ok = (D.region == "eastern-ok").values
O = D.rd_km_named.values
cty_te = sum(D[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te"]).values
R0 = (D.r4_in_conc + D.r4_ob_conc + D.r4_oo_conc).values + cty_te * ok
m14 = C.yh


def comp(R):
    Dd = R > 0.05
    T = cands.ratio_gap(O, R) * Dd
    return T, Dd


T0, D0 = comp(R0)
BP = np.where(D0, 0.06, 2 * m14)
y0 = np.where(D0, (T0 + BP) / 3, BP / 2)


def dy(R1):
    T1, D1 = comp(R1)
    y1 = np.where(D1, (T1 + BP) / 3, BP / 2)
    return y1 - y0, T1, D1


def u(cat, cls=("nm", "lo"), bands=("in", "ob")):
    return sum(d[f"u_{cat}_{c}_{b}"].values for c in cls for b in bands)


cand = {}
cand["dT_cur"] = dy(R0 + u("cur"))[0]                     # (a) unsigned current state/US designations
cand["dT_cur_lo"] = dy(R0 + u("cur", ("lo",)))[0]          # only those Overture files tertiary or lower
cand["dT_front"] = dy(R0 + u("front"))[0]                 # frontage / service roads in the reference
cand["dT_front_lo"] = dy(R0 + u("front", ("lo",)))[0]
cand["dT_hwyw"] = dy(R0 + u("hwyw"))[0]                   # '<Name> Highway' county highways
cand["dT_old"] = dy(R0 + u("old"))[0]                     # old highways (control: should be ~0)
cand["dT_all_a"] = dy(R0 + u("cur") + u("hwyw"))[0]
# region-edge: the copy of an outline highway that lies outside the region is missing from our data.
# Mirror estimate: invisible length ~ visible inside coverage of the outline (e_cov), x concurrency ~1.2
cand["dT_edge_cov"] = dy(R0 + 1.2 * d.e_cov.values)[0]
# rate estimate: interior boundary coverage rate per region x outline km x 1/2 (copy outside half the time)
rate = {}
for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]:
    m = (D.region == r).values & (d.e_km.values < 0.05)
    rate[r] = D.bc_cov1.values[m].sum() / (D.perim_m.values[m].sum() / 1000)
rr = D.region.map(rate).values
cand["dT_edge_rate"] = dy(R0 + 0.5 * rr * d.e_km.values)[0]
cand["edge_share"] = d.e_km.values / (D.perim_m.values / 1000)
# (b) wider boundary offsets: signed km 30-80 m outside counted as boundary copies
cand["dT_ob2"] = dy(R0 + D.ob2_sig.values)[0]
cand["dT_ob2_half"] = dy(R0 + 0.5 * D.ob2_sig.values)[0]
# (c) one nonlinear T_hat: R = mean of the three references (conc, boundary-coverage, local-name)
ref_bc = (D.bc_core + D.bc_cov1 + D.bc_cov2 + D.bc_cov3).values + cty_te * ok
ref_nm = (D.r5_in_dup + D.r5_ob_dup + D.r5_oo_dup).values + cty_te * ok
Rm = (R0 + ref_bc + ref_nm) / 3
cand["T_hat_mean"] = cands.ratio_gap(O, Rm) * (Rm > 0.05)
Rx = np.maximum.reduce([R0, ref_bc, ref_nm])
cand["T_hat_max"] = cands.ratio_gap(O, Rx) * (Rx > 0.05)
# nonlinear T on the local-name reference + unsigned + edge (everything we have)
Rall = ref_nm + u("cur") + 1.2 * d.e_cov.values
cand["T_hat_all"] = cands.ratio_gap(O, Rall) * (Rall > 0.05)

rows = []
for k, z in cand.items():
    z = np.nan_to_num(z)
    rh = z if k.startswith("dT_") else None
    s = screen(C, z, k, rh)
    s["sum_abs_z"] = round(float(np.abs(z[C.sc]).sum()), 2)
    s["n_big"] = int((np.abs(z[C.sc]) > 0.1).sum())
    rows.append(s); print(s, flush=True)
R = pd.DataFrame(rows)
R.to_csv(ROOT / "research/roads/screen_results.csv", index=False)
out = pd.DataFrame({"GEOID": F.GEOID.values, **{k: np.nan_to_num(v) for k, v in cand.items()}})
out.to_parquet(ROOT / "research/roads/candidates.parquet", index=False)
