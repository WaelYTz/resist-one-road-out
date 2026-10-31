"""Boundary candidates from samp2_<region>.parquet -> transport-gap variants -> screen against the m11 span at base m17.

Inputs: SAMP_DIR/samp2_<region>.parquet (src/new/boundary/sample2.py, one per scored region; default features/new),
the feature table, subs/m11_pocket.json (the span) and subs/m17_robust.npy (noise level).
Outputs: OUT_DIR/cand_bnd_<k>.parquet (GEOID, region, <k>) for k in T_side15, T_side30_inc, oneside_share, T_uns_inc,
out_far_flag, T_uns_inc_rural (default features/new; the names the probes' "source" fields point to), and the
regional splits of T_uns_inc and oneside_share in OUT_DIR/work/cand_bnd_<k>_<region>.parquet.
Usage: python -I src/new/boundary/screen_b.py [--samp SAMP_DIR] [--out OUT_DIR]     (a few seconds)
"""
import sys, json, glob, warnings, argparse
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
REPO = Path(__file__).resolve().parents[3]
ap = argparse.ArgumentParser()
ap.add_argument("--samp", default=str(REPO / "features" / "new"))
ap.add_argument("--out", default=str(REPO / "features" / "new"))
a = ap.parse_args()
SAMP = Path(a.samp)
OUT = Path(a.out)
(OUT / "work").mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / "src"))
from data import load
from gradprobe import design, FEATS_FROM
from lbcal import SCORED, SUBS
from probes import feature_table
import cands

F = feature_table()
d = F[["GEOID", "region"]].merge(load().drop(columns=["region"]), on="GEOID", how="left")
S = pd.concat([pd.read_parquet(p) for p in sorted(SAMP.glob("samp2_*.parquet"))]).drop_duplicates("GEOID")
regions_done = sorted(p.stem.replace("samp2_", "") for p in SAMP.glob("samp2_*.parquet"))
d = d.merge(S, on="GEOID", how="left").fillna({c: 0 for c in S.columns if c != "GEOID"})
col = lambda c: d[c].values if c in d else np.zeros(len(d))
sc = F["region"].isin(SCORED).values
done = F["region"].isin(regions_done).values
keep = sc & (F["water_only"].values == 0)

O = d["rd_km_named"].fillna(0).values
cty_te_ok = sum(d[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te"]).values * (d["region"] == "eastern-ok").values
core = d["bc_core"].fillna(0).values
# boundary reference from the side-resolved sample (concurrency-weighted), TIGER line assumed ON the boundary
B15 = col("sig_ex_0_conc") + sum(col(f"sig_{s}_{b}_conc") for s in ("in", "out") for b in (1, 2, 3))
OUT4 = col("sig_out_4_conc")                      # copy 15-30 m outside: bcov's 15 m window misses it
OUTN = sum(col(f"sig_out_{b}_conc") for b in (1, 2, 3, 4))
R15 = core + B15 + cty_te_ok
R30 = R15 + OUT4
UNS = col("uns_ex_0") + sum(col(f"uns_{s}_{b}") for s in ("in", "out") for b in (1, 2, 3))   # unsigned highway-class on boundary
T15 = cands.ratio_gap(O, R15) * (R15 > 0.05)
T30 = cands.ratio_gap(O, R30) * (R30 > 0.05)
Tu = cands.ratio_gap(O, R15 + UNS) * ((R15 + UNS) > 0.05)
D = F["D_conc"].values
cand = {
    "T_side15": T15,                                   # side-resolved boundary reference within 15 m (cf. T_bc)
    "T_side30_inc": T30 - T15,                         # extra gap from copies 15-30 m outside
    "oneside_share": np.where(R30 > 0.05, OUTN / np.maximum(R30, 1e-9), 0) * (O < R30),   # boundary ref with copy outside / ref
    "T_uns_inc": Tu - T15,                             # if unsigned highway-class boundary roads are in the reference
    "out_far_flag": ((OUT4 > 0.1) & (O < R30)).astype(float),
    "T_uns_inc_rural": (Tu - T15) * F["rural"].values,  # county highways (rural) are the plausible S1200 case
}
feats = json.loads((SUBS / f"{FEATS_FROM}.json").read_text())["model"]
X = design(F, feats)
yh = np.load(SUBS / "m17_robust.npy")
s2 = 0.0579 ** 2 * (yh + 0.02) / np.mean(yh[sc] + 0.02)            # level-scaled residual variance
N_PUB = 0.3 * sc.sum()
others = {k: F[k].values for k in ("T_bc", "T_conc", "T_name", "D_conc")}
rows = []
for k, z in cand.items():
    z = np.where(done, z, 0.0)
    beta = np.linalg.lstsq(X[keep], z[keep], rcond=None)[0]
    r = z - X @ beta
    share = np.sqrt(np.mean(r[keep] ** 2) / np.mean((z[keep] - z[keep].mean()) ** 2))
    v = r / np.sqrt(np.mean(r[keep] ** 2))
    sig = np.sqrt(0.7 / N_PUB * np.mean(v[keep] ** 2 * s2[keep]))      # noise sd of the measured gradient
    rr = {"cand": k, "nonzero": int((np.abs(z[sc]) > 1e-9).sum()), "mean": float(z[sc].mean()), "out_of_span": share,
          "orth_rms": float(np.sqrt(np.mean(r[keep] ** 2))), "noise_sd": sig}
    for c in (0.1, 0.2, 0.33):
        rr[f"z@{c}"] = c * rr["orth_rms"] / sig
    for nme, o in others.items():
        rr[f"r_{nme}"] = float(np.corrcoef(z[keep], o[keep])[0, 1]) if z[keep].std() > 0 else np.nan
    rr["by_region"] = {r_: int(((np.abs(z) > 1e-9) & (F["region"].values == r_)).sum()) for r_ in SCORED}
    rows.append(rr)
    pd.DataFrame({"GEOID": F["GEOID"], "region": F["region"], k: z}).to_parquet(OUT / f"cand_bnd_{k}.parquet", index=False)
pd.set_option("display.width", 250)
print("regions sampled:", regions_done)
print(pd.DataFrame(rows).round(4).to_string(index=False))

# regional split of the unsigned-boundary increment and the one-sided share (the reference's treatment of unsigned
# arterials may differ by state: Phoenix's arterial grid vs Oklahoma county highways)
print("\nby-region out-of-span rms and z@0.1 for T_uns_inc / oneside_share:")
for k in ("T_uns_inc", "oneside_share"):
    for r_ in SCORED:
        z = np.where(done & (F["region"].values == r_), cand[k], 0.0)
        if np.abs(z[keep]).sum() == 0:
            continue
        r = z - X @ np.linalg.lstsq(X[keep], z[keep], rcond=None)[0]
        o = np.sqrt(np.mean(r[keep] ** 2)); v = r / o
        sig = np.sqrt(0.7 / N_PUB * np.mean(v[keep] ** 2 * s2[keep]))
        print(f"  {k:14s} {r_:17s} nonzero {int((np.abs(z[sc])>1e-9).sum()):5d} orth_rms {o:.4f} z@0.1 {0.1*o/sig:5.2f}")
        pd.DataFrame({"GEOID": F["GEOID"], "region": F["region"], f"{k}_{r_}": z}).to_parquet(OUT / "work" / f"cand_bnd_{k}_{r_}.parquet", index=False)
