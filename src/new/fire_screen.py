"""Screen the site-based expected-fire-gap candidates against the m14 span (no labels, no slots).

For each candidate h: out-of-span share (vs the m11 span used by gradprobe), share left after ALL probed features,
correlation with the model's fire terms, private_sim's break-even coefficient, and the gradient-probe z-score
(mu / sigma) if the true coefficient on h is c (c in y units per unit of h).

Each finalist is saved as OUT_DIR/cand_<k>.parquet with columns GEOID, region, <k>, fire_w and <k>_cw = <k> x fire_w
(fire_w = composite weight of one fire gap, 0.5 / ((1 + pi_s)(2 + D_conc))); the probes use <k>_cw.
Inputs: SITES (default features/new/fire_sites_all.parquet, from fire_sites.py), subs/m14_grad.npy, subs/log.csv and
the feature table. Optional input CAND_ALL (default features/new/work/fire/cand_all.parquet) with bld_dL_km, n_bld_grid
and town_farlisted, made by src/new/fire_cand_all.py (a reconstruction: the original producer is lost; see
src/new/README.md). Without it the candidates bld_far and town_farlisted_f0 are skipped.
Usage: python -I src/new/fire_screen.py [--sites SITES] [--cand-all CAND_ALL] [--out OUT_DIR]     (a few seconds)
"""
import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--sites", default=str(ROOT / "features" / "new" / "fire_sites_all.parquet"))
ap.add_argument("--cand-all", default=str(ROOT / "features" / "new" / "work" / "fire" / "cand_all.parquet"))
ap.add_argument("--out", default=str(ROOT / "features" / "new"))
args = ap.parse_args()
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "work").mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT / "src"))
from data import load  # noqa: E402
from fit import N_PUB, probe_moments  # noqa: E402
from gradprobe import FEATS_FROM, design  # noqa: E402
from lbcal import SCORED, SUBS, load_log  # noqa: E402
from private_sim import penalty  # noqa: E402
from probes import feature_table  # noqa: E402

F = feature_table()
d = load()
S = pd.read_parquet(args.sites).drop(columns=["region"])
HAS_C = Path(args.cand_all).exists()
C = pd.read_parquet(args.cand_all).drop(columns=["region"]) if HAS_C else pd.DataFrame({"GEOID": S.GEOID})
if not HAS_C:
    print(f"{args.cand_all} not found: skipping bld_far and town_farlisted_f0", flush=True)
F = F.merge(S, on="GEOID", how="left").merge(C, on="GEOID", how="left")
F = F.merge(d[["GEOID", "s_cat", "s_cat_junk", "pop_total", "f_cat"]], on="GEOID", how="left")
num = [c for c in list(S.columns) + list(C.columns) if c != "GEOID"]
F[num] = F[num].fillna(0)
sc = F.region.isin(SCORED).values
keep = sc & (F.water_only.values == 0)
assert (F.loc[sc, "f_listed"] == F.loc[sc, "f_cat"]).mean() > 0.99
o_real = (F.s_cat - F.s_cat_junk).clip(lower=0).fillna(0).values
pi_s = np.where(o_real > 0, 1.0, 1 - np.exp(-(F.pop_total.fillna(0).values / 2700.0) * 0.2))
fw = 0.5 / (1 + pi_s) / (2 + F.D_conc.values)      # composite weight of one fire gap (fire + school types)
f0 = F.fire0.values > 0

cand = {
    "unl_gap": F.unl_gap.values,
    "unl_gap_f0": F.unl_gap.values * f0,                    # only where Overture lists no station (full gaps)
    "unl_gap_town": F.unl_gap_town.values,
    "unl_gap_anchor": F.unl_gap_anchor.values,
    "unl_gap_settle": F.unl_gap_settle.values,
    "unl_gap_civic": F.unl_gap_civic.values,
}
if HAS_C:
    cand["bld_far"] = f0 * np.clip((F.bld_dL_km.values - 3) / 5, 0, 1) * (F.n_bld_grid.values >= 300)
cand["unl_pany_f0"] = F.unl_pany.values * f0
if HAS_C:
    cand["town_farlisted_f0"] = f0 * (F.town_farlisted.values > 0)
for k in list(cand):
    cand[k + "_cw"] = cand[k] * fw
cand = {k: np.asarray(v, dtype=float) for k, v in cand.items()}

feats = json.loads((SUBS / f"{FEATS_FROM}.json").read_text())["model"]
X0 = design(F, feats)[keep]
Q, _ = np.linalg.qr(X0)
mom = probe_moments(F)
allp = [f for f in mom if f in F.columns and f != "water_only"]
QA, _ = np.linalg.qr(F.loc[keep, allp].values.astype(float))
yh = np.load(SUBS / "m14_grad.npy")
S14 = float(load_log().set_index("name").loc["m14_grad", "public_score"]) ** 2
s2 = S14 * (yh[keep] + 0.02) / np.mean(yh[keep] + 0.02)
base_pen = penalty(X0, s2)
ref = {c: F.loc[keep, c].values.astype(float) for c in ("fire_ev_gap", "fire_gap1b", "fac_struct")}
reg = F.region.values
rows = []
for k, h_all in cand.items():
    h = h_all[keep]
    hp = h - Q @ (Q.T @ h)
    hpa = h - QA @ (QA.T @ h)
    e2 = float(np.mean(hp ** 2))
    cost = penalty(np.column_stack([X0, h]), s2) - base_pen
    v = hp / np.sqrt(e2)
    sig = np.sqrt(0.7 / N_PUB * np.mean(v ** 2 * s2))
    rms = np.sqrt(np.mean(h ** 2))
    cs = (0.02, 0.04) if not k.endswith("_cw") else (0.2, 0.4)
    rows.append({"cand": k, **{f"n_{r[:2]}": int(((h_all > 0) & (reg == r) & keep).sum()) for r in SCORED},
                 "mean": h.mean(), "out_span": np.sqrt(e2) / rms, "out_allpr": np.sqrt(np.mean(hpa ** 2)) / rms,
                 **{f"r_{c[:9]}": np.corrcoef(h, ref[c])[0, 1] for c in ref},
                 "orth_rms": np.sqrt(e2), "breakeven_c": np.sqrt(max(cost, 0) / e2),
                 f"z@{cs[0]}": cs[0] * np.sqrt(e2) / sig, f"z@{cs[1]}": cs[1] * np.sqrt(e2) / sig,
                 f"dRMSE@{cs[1]}": np.sqrt(max(S14 - cs[1] ** 2 * e2 + max(cost, 0), 0)) - np.sqrt(S14)})
pd.set_option("display.width", 260)
R = pd.DataFrame(rows).set_index("cand")
print(R.round(4).to_string())
pd.DataFrame({"GEOID": F.GEOID, **cand}).to_parquet(OUT / "work" / "cand_vectors2.parquet", index=False)
# correlation among the main candidates (out-of-span parts)
M = {k: cand[k][keep] - Q @ (Q.T @ cand[k][keep]) for k in ("unl_gap_cw", "unl_gap_civic_cw", "unl_gap_settle_cw", "bld_far_cw",
                                                             "town_farlisted_f0_cw") if k in cand}
print(pd.DataFrame({a: {b: np.corrcoef(M[a], M[b])[0, 1] for b in M} for a in M}).round(2).to_string())
# finalists: raw tract feature + composite weight + composite-scaled direction source
# (unl_gap_town and unl_gap_anchor were saved by an earlier version of this script; kept so every saved file has a producer)
for k in ("unl_gap", "unl_gap_civic", "unl_gap_settle", "unl_gap_town", "unl_gap_anchor", "bld_far", "town_farlisted_f0"):
    if k not in cand:
        continue
    pd.DataFrame({"GEOID": F.GEOID, "region": F.region, k: cand[k], "fire_w": fw, f"{k}_cw": cand[f"{k}_cw"]}).to_parquet(
        OUT / f"cand_{k}.parquet", index=False)
