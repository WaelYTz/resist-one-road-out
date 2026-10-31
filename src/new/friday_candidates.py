"""Assemble research/friday_candidates.parquet, the source of the bundled probes q_m18_roads and q_m18_fireb
(research/bundles_m18.py) and of the single probes built at m14 from it.

The file was first assembled by hand; this script rebuilds it exactly (same rows, columns and values) from the two
research candidate tables:
  front    = research/roads/candidates.parquet:dTd_front      TX/AZ frontage roads (research/roads/variants2.py)
  bcrun    = research/roads/candidates.parquet:T_bc_w30_L232 - T_bc    run-length-filtered boundary coverage
             (research/roads/screen_bcrun.py) minus the feature table's T_bc (src/probes.py)
  ob2      = research/roads/candidates.parquet:dTd_ob2        (research/roads/variants2.py)
  firehole = research/pois/candidates.parquet:fire_hole_inc   (research/pois/build_cands.py)
  hwyw     = research/roads/candidates.parquet:dTd_hwyw       "<Name> Highway" county highways (variants2.py)
  anchor   = research/pois/candidates.parquet:fire_anchor_far (research/pois/build_cands.py)
  combo    = research/roads/candidates.parquet:dT_combo       (research/roads/cands_roads.py)
  estab_bq = max(0, 1 - (p_n / p_src_bq) / 5) where p_src_bq >= 3, else 0 (places vs BrightQuery-sourced places,
             src/features.py); used only by the m14 probe q_m14_estab_bq, not by the m18 bundles
Rows follow probes.feature_table(); a tract missing from a source table gets 0.
Usage: python -I src/new/friday_candidates.py [OUT_PARQUET]     (default research/friday_candidates.parquet; a few seconds)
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
from probes import feature_table  # noqa: E402


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "research" / "friday_candidates.parquet"
    F = feature_table()
    g = F["GEOID"].values
    ro = pd.read_parquet(ROOT / "research" / "roads" / "candidates.parquet").set_index("GEOID").reindex(g).fillna(0)
    po = pd.read_parquet(ROOT / "research" / "pois" / "candidates.parquet").set_index("GEOID").reindex(g).fillna(0)
    d = F[["GEOID"]].merge(load(), on="GEOID", how="left")
    pn, bq = d["p_n"].fillna(0).values, d["p_src_bq"].fillna(0).values
    x = pn / np.maximum(bq, 1e-9)
    estab_bq = np.where(bq >= 3, np.clip(1 - x / 5.0, 0, 1), 0.0)
    T = pd.DataFrame({
        "GEOID": g,
        "front": ro["dTd_front"].values,
        "bcrun": ro["T_bc_w30_L232"].values - F["T_bc"].values,
        "ob2": ro["dTd_ob2"].values,
        "firehole": po["fire_hole_inc"].values,
        "hwyw": ro["dTd_hwyw"].values,
        "anchor": po["fire_anchor_far"].values,
        "combo": ro["dT_combo"].values,
        "estab_bq": estab_bq,
    })
    out.parent.mkdir(parents=True, exist_ok=True)
    T.to_parquet(out, index=False)
    print(T.drop(columns="GEOID").astype(bool).sum().to_string(), "\n->", out)


if __name__ == "__main__":
    main()
