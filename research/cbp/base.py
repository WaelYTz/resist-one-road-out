"""Shared context for the CBP / building candidate screen (offline, no labels)."""
import sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from gradprobe import custom_vector, directions  # noqa
from lbcal import SCORED, SUBS  # noqa
from probes import feature_table  # noqa
from data import load  # noqa

F = feature_table()
D = load().set_index("GEOID").reindex(F["GEOID"].values).reset_index()
sc = F["region"].isin(SCORED).values
wat = F["water_only"].values > 0
keep = sc & ~wat
_, X, _, _ = directions(F, "m12_blend")
y18 = np.load(SUBS / "m18_step.npy")
y14 = np.load(SUBS / "m14_grad.npy")
cw = np.where(F["fac_all0"].values > 0, 0.7, 0.5) / np.where(F["D_conc"].values > 0, 3.0, 2.0)
urban = (D.ur_class.astype(str).str.lower() == "urban").values
special = D.GEOID.str[5:7].eq("98").values
MEAS = ["q_m17_fire_civic", "q_m17_fire_settle", "q_m17_cbp_bq", "q_m17_cbp_blg",
        "q_m13_divisor", "q_m13_dens", "q_m13_log_pop", "q_m13_cal"]
measured = {n: np.load(SUBS / f"{n}_v.npy") for n in MEAS}
M = np.array([v[keep] for v in measured.values()]).T


C_REAL = 0.19   # realised / hypothesised gradient on the two measured CBP candidates (0.167 bq_k4, 0.214 blg)


def gap(o, r):
    o = np.asarray(o, float); r = np.asarray(r, float)
    return np.where(r > 0, 1 - np.minimum(1, o / np.where(r > 0, r, 1)), 0.0)


def outspan(z):
    """out-of-span part of z (all-tract LS on scored non-water), not normalised"""
    z = np.where(sc, np.nan_to_num(np.asarray(z, float)), 0.0)
    v = z - X @ np.linalg.lstsq(X[keep], z[keep], rcond=None)[0]
    return np.where(wat, 0.0, v)


def report(name, z, r_hyp=None):
    """z: candidate (already in y units, i.e. gap x weight). r_hyp: hypothesised residual (default z itself)."""
    z = np.where(sc, np.nan_to_num(np.asarray(z, float)), 0.0)
    r = z if r_hyp is None else np.where(sc, np.asarray(r_hyp, float), 0.0)
    zp = outspan(z)
    orth = float(np.var(zp[keep]) / max(np.var(z[keep]), 1e-18))
    v = custom_vector(F, X, y18, z)
    x = v[keep]
    beta = np.linalg.lstsq(M, x, rcond=None)[0]
    new = 1 - np.var(M @ beta) / np.var(x)
    cor = {k: np.corrcoef(x, m[keep])[0, 1] for k, m in measured.items()}
    top = max(cor, key=lambda k: abs(cor[k]))
    # hypothesis bound: optimal step along out-of-span part (public-MSE gain), and along the part new vs measured
    g = np.mean(zp[sc] * r[sc]) ** 2 / max(np.mean(zp[sc] ** 2), 1e-18)
    vn = np.zeros_like(v); vn[keep] = x - M @ beta
    gn = np.mean(vn[sc] * r[sc]) ** 2 / max(np.mean(vn[sc] ** 2), 1e-18)
    S = 0.057613 ** 2
    s2 = S * (y18 + 0.02) / np.mean(y18[sc] + 0.02)
    sd = float(np.sqrt(0.7 / (0.3 * 9379) * np.mean(v[sc] ** 2 * s2[sc])))
    return dict(name=name, nz=int((np.abs(z[sc]) > 1e-12).sum()), orth=round(orth, 3), new=round(float(new), 3),
                corr_bq=round(cor["q_m17_cbp_bq"], 2), corr_blg=round(cor["q_m17_cbp_blg"], 2),
                maxcorr=f"{cor[top]:+.2f} {top.replace('q_m1', 'm1')}",
                m_hyp=round(float(np.sqrt(g)), 6), m_hyp_new=round(float(np.sqrt(gn)), 6),
                gain_rmse=round(float(np.sqrt(S - g) - np.sqrt(S)), 6),
                gain_rmse_new=round(float(np.sqrt(S - gn) - np.sqrt(S)), 6), sd=round(sd, 6),
                z_exp=round(-C_REAL * float(np.sqrt(gn)) / sd, 2),
                gain_exp=round(float(np.sqrt(S - (C_REAL ** 2) * gn) - np.sqrt(S)), 6),
                y18_nz=round(float(y18[sc & (np.abs(z) > 1e-12)].mean()), 4) if (np.abs(z[sc]) > 1e-12).any() else np.nan)


def load_ext():
    E = pd.concat([pd.read_parquet(ROOT / "research" / "cbp" / f"ext_{r}.parquet")
                   for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]])
    E = E.drop_duplicates("GEOID").set_index("GEOID").reindex(F["GEOID"].values)
    num = [c for c in E.columns if c not in ("region", "med_ms", "med_nms")]
    E[num] = E[num].fillna(0)
    return E.reset_index()
