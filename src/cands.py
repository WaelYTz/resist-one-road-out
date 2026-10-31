"""Structural candidate estimates per tract (permitted data only).

Target structure (official formula): y = mean of defined components among transport T, building B, poi P.
B and P are defined for ~all tracts, so with d = 1[transport defined], BP = B + P:
    y = BP/2 - d*BP/6 + d*T/3.
Each function below returns per-tract structural estimates; lbcal.py fits global weights.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SIG = [f"rd_{r}_{g}" for r in ["I", "US", "ST"] for g in ["nm", "te", "lo"]]


def ratio_gap(have, ref, eps=1e-9):
    have = np.asarray(have, float)
    ref = np.asarray(ref, float)
    return np.where(ref > eps, 1 - np.minimum(1.0, have / np.maximum(ref, eps)), 0.0)


def transport(d: pd.DataFrame, ob_w=1.0, ob2_w=0.0, cty_w=0.0, bus_w=0.0, min_km=0.05) -> pd.DataFrame:
    """Reference highway length ~ signed Interstate/US/State km inside + boundary-hugging km outside."""
    sig_in = d[SIG].sum(axis=1)
    ref = (sig_in + ob_w * d["ob_sig"] + ob2_w * d["ob2_sig"]
           + cty_w * (d["rd_CTY_nm"] + d["rd_CTY_te"]) + bus_w * (d["rd_BUS_nm"] + d["rd_BUS_te"] + d["rd_BUS_lo"]))
    O = d["rd_km_named"]
    dfn = (ref > min_km).astype(float)
    T = ratio_gap(O, ref) * dfn
    return pd.DataFrame({"T": T, "D": dfn, "ref_km": ref, "O_km": O}, index=d.index)


def facility(d: pd.DataFrame, w_name=1.0, w_alt=1.0, w_prot=1.0, w_bld=1.0) -> pd.DataFrame:
    """Facility half from Overture-internal evidence: category count vs category + misfiled evidence."""
    out = {}
    ev = {
        "fire": (d["p_fire"], w_name * d["p_fire_nameoth"] + w_alt * d["p_fire_altoth"]
                 + w_prot * d["p_fireprot"] + w_bld * d["b_fire"]),
        "ems": (d["p_ems"], w_name * d["p_ems_nameoth"] + w_alt * d["p_ems_altoth"]),
        "school": (d["p_school"], w_name * d["p_school_nameoth"] + w_alt * d["p_school_altoth"]),
    }
    num = np.zeros(len(d))
    den = np.zeros(len(d))
    for k, (cat, extra) in ev.items():
        # misfiled evidence can duplicate an in-category record: use max(cat, extra) as reference count
        refc = np.maximum(cat, extra)
        g = ratio_gap(cat, refc)
        dk = (refc > 0).astype(float)
        out[f"g_{k}"] = g * dk
        out[f"d_{k}"] = dk
        num += g * dk
        den += dk
    out["fac"] = np.where(den > 0, num / np.maximum(den, 1), 0.0)
    out["fac_def"] = (den > 0).astype(float)
    return pd.DataFrame(out, index=d.index)
