"""CBP-half candidates: tracts where Overture likely lists fewer places than the reference counts establishments.

Self-contained rebuild of the three saved candidates from columns the repository already produces (src/features.py
per-tract Overture counts, read with data.load(), and the feature table from probes.feature_table()):
  pn = p_n (Overture places in the tract), bq = p_src_bq (places with a BrightQuery source), bl = b_large (Overture
  buildings over 2,000 m2 in EPSG:5070); gap(o, r) = max(0, 1 - o / r) for r > 0, else 0.
  bq_k4        = gap(pn, 4 bq)                                   registered businesses vs places
  blg_c5_urbsp = gap(pn, 5 bl) x 1[urban or special-use tract]    big buildings, few places (industrial / special use)
                 urban = ur_class "urban"; special use = census tract code 98xx (GEOID[5:7] == "98")
  bq_soft      = sum_j w_j gap(pn, k_r q_j bq), q_j = exp(-0.35 t_j) for 41 points t_j in [-2.5, 2.5], w_j ~ N(0, 1)
                 density weights normalised to 1 (a log-normal spread of the multiplier, sd 0.35), and the regional
                 multiplier k_r = 4.5 / 2.8 / 3.0 / 3.1 for OK / AZ / CA / TX (3.0 elsewhere)
Component weight (cbp_w): cw = 0.5 / (2 + D_conc) x (1 + 0.4 x 1[p_fire = p_ems = p_school = 0]), i.e. the composite
weight of the establishment half, times 1.4 where Overture lists no fire, EMS or school place. The 1.4 factor is a
hand-set constant: its rationale is not recorded (one plausible reading: in such tracts the facility half may be
undefined, which raises the establishment half's weight). The multipliers 4, 5, k_r and 0.35 were also set by hand.
Each output has GEOID, region, <name>, cbp_w and <name>_cw = <name> x cbp_w on scored tracts (0 elsewhere); the
probes q_m17_cbp_bq and q_m17_cbp_blg use bq_k4_cw and blg_c5_urbsp_cw.
An earlier version also screened cro_soft (from a building-tag table, bldg_comm, that is not in the repository) and
blg_c5_rural; neither was saved (blg_c5_rural is rebuilt in research/cbp/final_cands.py).
Reads only Overture-derived counts, ur_class and the GEOID; no removed layer and no excluded strata column.
Usage: python -I src/new/cbp_candidates.py [OUT_DIR]     (default features/new; a few seconds)
  -> OUT_DIR/cand_bq_k4.parquet, cand_blg_c5_urbsp.parquet, cand_bq_soft.parquet
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from data import load  # noqa: E402
from lbcal import SCORED  # noqa: E402
from probes import feature_table  # noqa: E402

K_REGION = {"eastern-ok": 4.5, "maricopa-az": 2.8, "northern-ca": 3.0, "south-central-tx": 3.1}


def gap(o, r):
    """max(0, 1 - o / r) where r > 0, else 0."""
    return np.where(r > 0, np.maximum(0.0, 1 - o / np.where(r > 0, r, 1)), 0.0)


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "features" / "new"
    out_dir.mkdir(parents=True, exist_ok=True)
    F = feature_table()
    d = F[["GEOID", "region"]].merge(load().drop(columns=["region"]), on="GEOID", how="left")
    sc = F["region"].isin(SCORED).values
    pn = d["p_n"].fillna(0).values.astype(float)
    bq = d["p_src_bq"].fillna(0).values.astype(float)
    bl = d["b_large"].fillna(0).values.astype(float)
    fac0 = ((d["p_fire"].fillna(0) == 0) & (d["p_ems"].fillna(0) == 0) & (d["p_school"].fillna(0) == 0)).values
    cw = 0.5 / (2 + F["D_conc"].values) * (1 + 0.4 * fac0)
    urban = (d["ur_class"].astype(str).str.lower() == "urban").values
    special = d["GEOID"].str[5:7].eq("98").values                  # census special-land-use tracts (airports, bases, ...)
    t = np.linspace(-2.5, 2.5, 41)
    qs = np.exp(t * 0.35)
    wq = np.exp(-0.5 * t ** 2)
    wq /= wq.sum()
    kreg = pd.Series(F["region"].values).map(K_REGION).fillna(3.0).values
    cands = {
        "bq_soft": sum(w * gap(pn, kreg * q * bq) for q, w in zip(1 / qs, wq)),
        "bq_k4": gap(pn, 4.0 * bq),
        "blg_c5_urbsp": gap(pn, 5.0 * bl) * (urban | special),
    }
    for n, z in cands.items():
        zc = np.where(sc, z * cw, 0.0)
        pd.DataFrame({"GEOID": F["GEOID"], "region": F["region"], n: z, "cbp_w": cw, f"{n}_cw": zc}).to_parquet(
            out_dir / f"cand_{n}.parquet", index=False)
        print(f"{n}: nonzero on scored tracts {int((zc[sc] > 0).sum())}, mean {zc[sc].mean():.5f}", flush=True)
    print("special-use 98xx tracts scored:", int((special & sc).sum()), "->", out_dir)


if __name__ == "__main__":
    main()
