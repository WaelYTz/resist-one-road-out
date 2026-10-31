"""Load per-tract features (from src/features.py) + selected permitted strata columns."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FEAT = Path(os.environ.get("BB_FEATURES_DIR", ROOT / "features"))
REGIONS = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]

# Strata columns used as features. Deliberately EXCLUDED (footprint/housing-count derived, organiser ruling
# pending): usfs_BuildingCount_sum, usfs_BuildingCover_mean, usfs_BuildingDensity_mean, usfs_HUCount_sum,
# usfs_HUDen_mean, carbonplan_buildings.
STRATA_COLS = [
    "GEOID", "COUNTYFP", "ALAND", "pop_total", "pop_urban", "pct_urban", "ur_class",
    "svi_overall", "svi_socioeconomic", "svi_household", "svi_minority", "svi_housing_transport",
    "cvi_overall", "cvi_baseline", "cvi_climate", "cvi_baseline_infrastructure",
    "ruca_primary", "ruca_pop_density", "rucc_2023", "rucc_metro", "nchs_2013",
    "tribal_any", "tribal_pct", "tribal_legal", "tribal_statistical",
    "usdm_summer_dsci", "usfs_WHP_mean", "usfs_RPS_mean", "usfs_Exposure_mean", "usfs_PopCount_sum",
    "epht_heat_days_summer", "mtbs_wildfire_ever", "nifc_wildfire_ever", "fod_fires",
    "ghcn_stations_in_tract", "ghcn_any_nearest_km",
]


def load(regions=REGIONS) -> pd.DataFrame:
    parts = []
    for r in regions:
        f = pd.read_parquet(FEAT / f"{r}-features.parquet")
        f = f[[c for c in f.columns if not c.startswith(("ob_", "ib_"))]]  # superseded by bands.py
        for extra in ["bands", "pois2", "routes3", "routes4", "links", "bcov", "routes5", "fire3"]:
            bp = FEAT / f"{r}-{extra}.parquet"
            if bp.exists():
                f = f.merge(pd.read_parquet(bp), on="GEOID", how="left")
        s = pd.read_parquet(ROOT / "data" / "strata" / r / f"{r}-strata-tract-table.parquet")
        s = s[[c for c in STRATA_COLS if c in s.columns]]
        f = f.merge(s, on="GEOID", how="left")
        parts.append(f)
    df = pd.concat(parts, ignore_index=True)
    df["county"] = df["GEOID"].str[:5]
    df["state"] = df["GEOID"].str[:2]
    for c in ["tribal_any", "tribal_legal", "tribal_statistical", "rucc_metro", "mtbs_wildfire_ever", "nifc_wildfire_ever"]:
        if c in df:
            df[c] = df[c].astype(float)
    df["rural"] = (df["ur_class"].astype(str).str.lower() == "rural").astype(float)
    df["area_km2"] = df["area_m2"] / 1e6
    df["aland_km2"] = df["ALAND"] / 1e6
    df["water_frac"] = (1 - df["ALAND"] / df["area_m2"]).clip(0, 1)
    df["pop_dens"] = df["pop_total"] / df["aland_km2"].clip(lower=0.01)
    return df
