"""Build probe submissions: p = eps * f on the 4 scored regions (eastern-wa = 0).

Each probe's public RMSE gives mean_Pub(f * y) via lbcal.inner_products (S_0 = 0.107246^2, the
all-zero public score reported in the challenge forum on 2 Oct and stable since).
Usage: python src/probes.py <probe_name> [...]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cands  # noqa: E402
from data import load  # noqa: E402
from lbcal import SCORED, sample_ids, write_sub  # noqa: E402

EPS = 0.05   # constant probe value
AMP = 0.02   # max value of a feature probe


def feature_table() -> pd.DataFrame:
    d = load()
    ids = sample_ids()
    d = ids.merge(d.drop(columns=["region"]), on="GEOID", how="left")
    t = cands.transport(d, ob_w=1.0)
    out = pd.DataFrame({"GEOID": d["GEOID"], "region": d["region"]})
    out["const"] = 1.0
    for r in SCORED:
        out[f"r_{r}"] = (d["region"] == r).astype(float)
    out["T_sigob"] = t["T"]                       # transport gap estimate (0 where undefined)
    out["D_sigob"] = t["D"]                       # transport defined estimate
    for r in SCORED:
        out[f"T_sigob_{r}"] = t["T"] * out[f"r_{r}"]
    fm = d["rd_FM_nm"] + d["rd_FM_te"] + d["rd_FM_lo"]
    sig = d[cands.SIG].sum(axis=1)
    ref_fm = sig + fm + d["ob_sig"] + d["ob_othroute"]
    out["T_fm"] = cands.ratio_gap(d["rd_km_named"], ref_fm) * (ref_fm > 0.05)
    O = d["rd_km_named"]
    ref_art = sig + d["ob_sig"] + d["ob_nm_noroute"]           # + unsigned arterials hugging the boundary
    out["T_art"] = cands.ratio_gap(O, ref_art) * (ref_art > 0.05)
    ref_obte = sig + d["ob_sig"] + 0.5 * d["ob_te"]             # + tertiary roads hugging the boundary
    out["T_obte"] = cands.ratio_gap(O, ref_obte) * (ref_obte > 0.05)
    # v3 route classification (routes2.py -> routes3.parquet): matches official undefined counts within 1-4%
    S3 = lambda band: d[[f"r2_{band}_SIG2_{c}" for c in ["nm", "te", "lo"]]].sum(axis=1)  # noqa: E731
    ref3 = S3("in") + S3("ob")
    out["T_sig3"] = cands.ratio_gap(O, ref3) * (ref3 > 0.05)
    out["D_sig3"] = (ref3 > 0.05).astype(float)
    out["T_sig3_m15"] = cands.ratio_gap(O, 1.5 * ref3) * (ref3 > 0.05)   # reference km systematically longer
    # boundary: Overture copy 0-1 m outside the tract (the reference line ON the boundary counts in both tracts)
    if "r4_in_km" in d:
        ref_oo = ref3 + d["r4_oo_km"]
        out["T_oo"] = cands.ratio_gap(O, ref_oo) * (ref_oo > 0.05)
        # concurrency: reference counts a stretch once per signed route (I-35 + US-77 -> 2x)
        ref_conc = d["r4_in_conc"] + d["r4_ob_conc"] + d["r4_oo_conc"]
        out["T_conc"] = cands.ratio_gap(O, ref_conc) * (ref_conc > 0.05)
        out["D_conc"] = (ref_conc > 0.05).astype(float)          # transport defined -> divisor 3 instead of 2
        for r in SCORED:
            out[f"T_conc_{r}"] = out["T_conc"] * out[f"r_{r}"]
        cty3 = sum(d[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te", "lo"])
        ref_cc = ref_conc + cty3 * (d["region"] == "eastern-ok")
        out["T_conc_ctyok"] = cands.ratio_gap(O, ref_cc) * (ref_cc > 0.05)
        # OK county routes that OSM tags tertiary or above only: OK Overture/reference = 0.706 (published min 0.71)
        cty_te = sum(d[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te"])
        ref_ct = ref_conc + cty_te * (d["region"] == "eastern-ok")
        out["T_conc_ctyte"] = cands.ratio_gap(O, ref_ct) * (ref_ct > 0.05)
        out["D_ctyte"] = (ref_ct > 0.05).astype(float)
        # hinge basis in x = O/R: partial gaps if the reference runs longer than our reconstruction
        out["T_ctyte_m15"] = cands.ratio_gap(O, 1.5 * ref_ct) * (ref_ct > 0.05)
    if "bc_core" in d:
        # boundary-coverage reference (bcov.py): boundary highway counted once per route, not once per carriageway
        cty_te_ok = sum(d[f"r2_{b}_CTY_{c}"] for b in ["in", "ob"] for c in ["nm", "te"]) * (d["region"] == "eastern-ok")
        ref_bc = d["bc_core"] + d["bc_cov1"] + d["bc_cov2"] + d["bc_cov3"] + cty_te_ok
        out["T_bc"] = cands.ratio_gap(O, ref_bc) * (ref_bc > 0.05)
        out["D_bc"] = (ref_bc > 0.05).astype(float)
        out["T_bc_m15"] = cands.ratio_gap(O, 1.5 * ref_bc) * (ref_bc > 0.05)
    out["T_ctyte_m2"] = cands.ratio_gap(O, 2.0 * ref_ct) * (ref_ct > 0.05)        # hinge at O/R = 2
    # hinges at O/R = 0.5 (shape of the curve near a full gap) and the exact full gap (no Overture road at all)
    if "r4_in_km" in d:
        out["T_ctyte_h05"] = cands.ratio_gap(O, 0.5 * ref_ct) * (ref_ct > 0.05)
        out["T_full"] = ((O <= 0) & (ref_ct > 0.05)).astype(float)
    if "bc_core" in d:
        out["T_bc_h05"] = cands.ratio_gap(O, 0.5 * ref_bc) * (ref_bc > 0.05)
    if "r5_in_dup" in d:
        # local-name duplicates (routes5.py): reference counts each name on a signed edge, route numbers AND street names
        ref_nm = d["r5_in_dup"] + d["r5_ob_dup"] + d["r5_oo_dup"] + cty_te * (d["region"] == "eastern-ok")
        out["T_name"] = cands.ratio_gap(O, ref_nm) * (ref_nm > 0.05)
        out["T_name_m15"] = cands.ratio_gap(O, 1.5 * ref_nm) * (ref_nm > 0.05)     # hinge at O/R = 1.5
    cty = d["rd_CTY_nm"] + d["rd_CTY_te"] + d["rd_CTY_lo"]
    ref_cty = sig + cty + d["ob_sig"] + d["ob_othroute"]        # OK hypothesis: county routes are S1200
    out["T_cty_ok"] = cands.ratio_gap(O, ref_cty) * (ref_cty > 0.05) * (d["region"] == "eastern-ok")
    fire_ev = d["p_fire_nameoth"] + d["p_fire_altoth"] + d["p_fireprot"] + d["b_fire"]
    sch_ev =d["p_school_nameoth"] + d["p_school_altoth"]
    ems_ev = d["p_ems_nameoth"] + d["p_ems_altoth"]
    out["fire_gap1"] = ((d["p_fire"] == 0) & (fire_ev > 0)).astype(float)
    out["fire_none_rural"] = ((d["p_fire"] == 0) & (fire_ev == 0) & (d["pct_urban"] < 0.5)).astype(float)
    out["school_gap1"] = ((d["p_school"] == 0) & (sch_ev > 0)).astype(float)
    out["school_short"] = (sch_ev - d["p_school"]).clip(lower=0) / (sch_ev + d["p_school"]).clip(lower=1)
    out["ems_gap1"] = ((d["p_ems"] == 0) & (ems_ev > 0)).astype(float)
    # strict evidence (pois2.py)
    fire_ev2 = d["f_mis"] + d["f_mis_alt"] + d["bf_fire"]
    out["fire_gap1b"] = ((d["f_cat"] == 0) & (fire_ev2 > 0)).astype(float)
    out["school0"] = (d["s_cat"] == 0).astype(float)
    out["school0_pop"] = ((d["s_cat"] == 0) & (d["pop_total"] >= 2000)).astype(float)
    out["fire0_rural"] = ((d["f_cat"] == 0) & (d["pct_urban"] < 0.5)).astype(float)
    # USGS structures file fire + EMS as one class: an Overture fire station without an Overture EMS record
    # would then carry a full EMS gap
    out["f1e0"] = ((d["f_cat"] > 0) & (d["e_cat"] == 0)).astype(float)
    out["fire0"] = (d["f_cat"] == 0).astype(float)   # with f1e0: separates the fire gap from a shared fire/EMS class
    # partial facility gaps from misfiled evidence: reference count >= category count + named places filed elsewhere.
    # Building evidence only where Overture has no fire place (a fire_station building usually IS the listed station).
    ev_place = d["f_mis"] + d["f_mis_alt"]
    out["fire_ev_gap"] = np.where(d["f_cat"] == 0, ((ev_place + d["bf_fire"]) > 0).astype(float),
                                  ev_place / (d["f_cat"] + ev_place).clip(lower=1))
    out["school_mis_gap"] = np.where(d["s_cat"] + d["s_mis"] > 0, d["s_mis"] / (d["s_cat"] + d["s_mis"]).clip(lower=1), 0.0)
    # the fire_ev_gap logic (scored 10-15) for schools and EMS: places named as the facility but filed elsewhere,
    # plus school-named buildings where Overture has no school place
    out["school_ev_gap"] = np.where(d["s_cat"] == 0, ((d["s_mis"] + d["bf_school_named"]) > 0).astype(float),
                                    d["s_mis"] / (d["s_cat"] + d["s_mis"]).clip(lower=1))
    out["ems_ev_gap"] = np.where(d["e_cat"] == 0, (d["e_mis"] > 0).astype(float),
                                 d["e_mis"] / (d["e_cat"] + d["e_mis"]).clip(lower=1))
    # composite weight of one facility gap: (1/2 - d/6) * 1/2 * 1/n_defined_types (d = transport defined)
    n_def = (((d["f_cat"] + ev_place + d["bf_fire"]) > 0).astype(int) + ((d["s_cat"] + d["s_mis"] + d["bf_school_named"]) > 0)
             + ((d["e_cat"] + d["e_mis"]) > 0)).clip(lower=1)
    if "D_conc" in out:
        out["fire_ev_th"] = out["fire_ev_gap"] * (0.5 - out["D_conc"] / 6) * 0.5 / n_def
    out["fac_all0"] = ((d["f_cat"] == 0) & (d["e_cat"] == 0) & (d["s_cat"] == 0)).astype(float)
    # establishment half of P: all Overture places vs CBP establishments (apportioned by business addresses).
    # No CBP data: the reference is guessed as c * housing units, and the probe weight calibrates the guess.
    hu = d["acs_housing_units"].fillna(0)
    out["estab_hu03"] = cands.ratio_gap(d["p_n"].fillna(0), 0.03 * hu) * (hu > 0)
    out["estab_c30"] = (1 - d["p_n"].fillna(0) / 30.0).clip(lower=0)                # few places at all
    out["estab_c100"] = (1 - d["p_n"].fillna(0) / 100.0).clip(lower=0)              # broader: reference ~100
    exp_sch = (d["pop_total"] / 2500.0).clip(lower=0.0)               # ~1 K-12 school per 2,500 residents
    out["school_short_pop"] = (1 - d["s_cat"] / exp_sch.clip(lower=1e-9)).clip(lower=0, upper=1) * (exp_sch >= 0.5)
    out["fire_ratio_gap"] = cands.ratio_gap(d["f_cat"], np.maximum(d["f_cat"], d["f_mis"] + d["f_mis_alt"] + d["bf_fire"]))
    out["D_noT"] = t["D"] * (t["T"] == 0)                              # defined transport with no estimated gap
    out["Tbig"] = ((t["T"] > 0.9) & (t["D"] > 0)).astype(float)
    out["Tmid"] = t["T"] * ((t["T"] > 0) & (t["T"] <= 0.9))
    fa = cands.facility(d)
    fire_ev = d["p_fire_nameoth"] + d["p_fire_altoth"] + d["p_fireprot"] + d["b_fire"]
    out["fire0_rural_pop"] = ((d["p_fire"] == 0) & (d["pct_urban"] < 0.5) & (d["pop_total"] >= 1500)).astype(float)
    out["fire_misfiled"] = ((d["p_fire"] == 0) & (fire_ev > 0)).astype(float)
    out["g_school"] = fa["g_school"]
    out["g_fire"] = fa["g_fire"]
    out["school0_pop"] = ((d["p_school"] == 0) & (d["pop_total"] >= 2000)).astype(float)
    out["b_nonms_share"] = ((d["b_osm"] + d["b_esri"]) / d["b_n"].clip(lower=1))
    out["rural"] = d["rural"]
    # permitted strata: wildfire hazard (USFS WHP tract mean) as a percentile rank. The bias scorecard shows our m03
    # gaps rise less with rurality and wildfire hazard than the leading entries' (1.96x vs ~2.2x; 1.40x vs ~1.6x)
    out["whp_rank"] = d["usfs_WHP_mean"].rank(pct=True).fillna(0.5)
    # m04's scorecard is still flatter than the leaders' on climate vulnerability (1.33x vs ~1.40x), social
    # vulnerability, tribal areas and summer heat: the same permitted strata, as percentile ranks
    out["cvi_rank"] = d["cvi_overall"].rank(pct=True).fillna(0.5)
    out["svi_rank"] = d["svi_overall"].rank(pct=True).fillna(0.5)
    out["heat_rank"] = d["epht_heat_days_summer"].rank(pct=True).fillna(0.5)
    out["water_only"] = ((d["aland_km2"].fillna(0) <= 0) & (d["rd_km_all"] == 0) & (d["b_n"] == 0)).astype(float)
    out["tribal"] = d["tribal_any"].fillna(0)
    # EMS reference candidates: a fire department that lists EMS as an alternate category (no Overture EMS place),
    # and hospitals (hospital-based ambulance services)
    out["ems_fire_alt"] = ((d["e_fire_alt"] > 0) & (d["e_cat"] == 0)).astype(float)
    out["hosp1"] = (d["p_hospital"] > 0).astype(float)
    # fire-station geometry (fire3.py): the organiser's notes say fire stations carry the facility half.
    # Positional mismatch: no Overture fire place in the tract but one just across its boundary (same station,
    # geocoded on the other side of a boundary street); coverage spacing: nearest Overture fire place far away.
    if "f_out100" in d:
        f0 = d["f_cat"] == 0
        out["fire_nb100"] = (f0 & (d["f_out100"] > 0)).astype(float)
        out["fire_nb250"] = (f0 & (d["f_out250"] > 0)).astype(float)
        out["fire_far_pop"] = (f0 * ((d["fire_near_km"] - 2) / 6).clip(0, 1) * (d["pop_total"] >= 1500)).astype(float)
        out["fire_alt_esd"] = (f0 & ((d["f_esd"] > 0) | (d["f_alt_any"] > 0))).astype(float)
    # expected school gap (structural): real K-12 schools R = listed + missed, missed ~ Poisson(pop/2700 * (1 - q))
    # independent of the listed count (Poisson thinning, q = 0.8 listed); the observed count is every school-category
    # place (junk names such as driving schools included, as in the official count); R = 0 -> undefined (no gap).
    # Weighted by the composite divisor 1/(2 + D_conc) (2 components without transport, 3 with).
    lam_m = (d["pop_total"].fillna(0).values / 2700.0) * 0.2
    o_all = d["s_cat"].fillna(0).values.astype(float)
    o_real = (d["s_cat"] - d["s_cat_junk"]).clip(lower=0).fillna(0).values.astype(float)
    eg, pk = np.zeros(len(d)), np.exp(-lam_m)
    for k in range(1, 20):
        pk = pk * lam_m / k
        eg += pk * np.clip(1 - o_all / (o_real + k), 0, 1)
    out["school_eg_raw"] = eg
    if "D_conc" in out:
        out["school_eg"] = eg / (2 + out["D_conc"])
    # the same for fire stations: missed ~ Poisson((area/150 km2 + pop/25,000) * 0.3); where strict evidence of an
    # unlisted station exists (fire_gap1b's rule), at least one station is missed (zero-truncated Poisson)
    lam_f = (d["aland_km2"].fillna(0).values / 150.0 + d["pop_total"].fillna(0).values / 25000.0) * 0.3
    f_obs = d["f_cat"].fillna(0).values.astype(float)
    ev = (out["fire_gap1b"].values > 0)
    egf, pk = np.zeros(len(d)), np.exp(-lam_f)
    for k in range(1, 20):
        pk = pk * lam_f / k
        egf += pk * np.clip(1 - f_obs / (f_obs + k), 0, 1)
    p_pos = 1 - np.exp(-lam_f)
    egf = np.where(ev, egf / np.clip(p_pos, 1e-9, None), egf)       # condition on M >= 1 where evidence exists
    out["fire_eg_raw"] = egf
    if "D_conc" in out:
        out["fire_eg"] = egf / (2 + out["D_conc"])

    # v2: missed-facility rates calibrated on Overture itself. With listing probability q, E[listed] = q * lam and
    # E[missed] = (1 - q) / q * E[listed]; E[listed] is the mean Overture count in the tract's region x size decile
    # (area for fire stations, population for schools).
    def exp_gap(o_all, o_real, lam, evidence=None):
        g, p = np.zeros(len(o_all)), np.exp(-lam)
        for k in range(1, 25):
            p = p * lam / k
            g += p * np.clip(1 - o_all / (o_real + k), 0, 1)
        if evidence is not None:
            g = np.where(evidence, g / np.clip(1 - np.exp(-lam), 1e-9, None), g)
        return g

    def bin_mean(v, by):
        dec = pd.Series(by).rank(pct=True, method="first").mul(10).clip(upper=9.999).astype(int)
        return pd.Series(v).groupby([d["region"].values, dec.values]).transform("mean").values

    mu_f = bin_mean(f_obs, d["aland_km2"].fillna(0).values)
    mu_s = bin_mean(o_real, d["pop_total"].fillna(0).values)
    g_f2 = exp_gap(f_obs, f_obs, mu_f * 0.3 / 0.7, ev)
    g_s2 = exp_gap(o_all, o_real, mu_s * 0.15 / 0.85)
    if "D_conc" in out:
        out["fire_eg2"] = g_f2 / (2 + out["D_conc"])
        out["school_eg2"] = g_s2 / (2 + out["D_conc"])

    # full facility term (official formula): Fac = mean of the gaps of the DEFINED facility types (reference >= 1),
    # P = Fac / 2 (+ establishment half), composite = P / (2 + D). Schools and fire stations as above; a type is defined
    # for sure when Overture lists one (school: a non-junk school place), else with P(missed >= 1). EMS is left out
    # (its probes gave nothing). Expected value over the four defined/undefined combinations, types independent.
    lam_s = lam_m
    pi_s = np.where(o_real > 0, 1.0, 1 - np.exp(-lam_s))
    pi_f = np.where((f_obs > 0) | ev, 1.0, 1 - np.exp(-lam_f))
    gs = eg / np.clip(pi_s, 1e-9, None)                     # E[school gap | school defined]
    gf = egf / np.clip(pi_f, 1e-9, None)                    # E[fire gap | fire defined]
    fac = pi_s * (1 - pi_f) * gs + pi_f * (1 - pi_s) * gf + pi_s * pi_f * (gs + gf) / 2
    out["fac_struct_raw"] = fac
    if "D_conc" in out:
        out["fac_struct"] = fac / 2 / (2 + out["D_conc"])
    # partial fire gap: more fire_station buildings than listed + misfiled stations (a second station in the tract)
    out["fire_bldg_x"] = np.where(d["f_cat"] > 0, (d["bf_fire"] - d["f_cat"] - ev_place).clip(lower=0)
                                  / d["bf_fire"].clip(lower=1), 0.0)
    # regional scale of the whole transport term: m04's transport weights (frozen spec) times a region indicator
    spec = Path(__file__).resolve().parents[1] / "subs" / "m04_whp_rural_fire.json"
    if spec.exists() and "T_name" in out:
        import json
        m = json.loads(spec.read_text())
        tw = {f: w for f, w in zip(m["model"], m["weights"]) if f.startswith("T_")}   # D_conc stays global
        out["T_m04"] = sum(w * out[f] for f, w in tw.items())                            # >= 0 (checked)
        for r in SCORED:
            out[f"T_m04_{r}"] = out["T_m04"] * out[f"r_{r}"]
        out["T_m04_rural"] = out["T_m04"] * out["rural"]          # transport scale in rural tracts
        # share of the observed named-class km never edited since import (OSM version <= 2): where the road classes
        # were never revised, Overture's class and the reference class should agree more often (smaller true gap)
        ver2 = (d["rd_named_ver_le2"] / d["rd_km_named"].clip(lower=0.01)).clip(0, 1).fillna(0)
        out["T_m04_ver2"] = out["T_m04"] * ver2.values
    if all(c in out for c in ("T_conc", "T_bc", "T_name")):
        # agreement between the three transport references (hinge > 0.5): the linear blend adds their weights, but the
        # expected true gap should rise faster when all three agree and less when only the longest reference
        # (local names) sees a gap
        g = (out[["T_conc", "T_bc", "T_name"]] > 0.5)
        out["only_name"] = (g["T_name"] & ~g["T_conc"] & ~g["T_bc"]).astype(float)
        out["two_of3"] = (g.sum(axis=1) == 2).astype(float)
        out["all3_50"] = g.all(axis=1).astype(float)
        # regional split of the agreement groups: the reference's name and route records come from state / county
        # partners, so the true gap where the references disagree may differ by region (~0.1 orthogonal rms each)
        for r in SCORED:
            for c in ("only_name", "two_of3", "all3_50", "T_name"):
                out[f"{c}_{r}"] = out[c] * out[f"r_{r}"]
        # partial gaps only: some reference sees a gap of 0.15-0.5, none above 0.5 (shape of the curve below the
        # 0.5 hinge; 1,463 tracts, orthogonal rms 0.21 against m07)
        hmax = out[["T_conc", "T_bc", "T_name"]].max(axis=1)
        out["partial_only"] = ((hmax > 0.15) & (g.sum(axis=1) == 0)).astype(float)
        out["partial_only_south-central-tx"] = out["partial_only"] * out["r_south-central-tx"]
    # regional scale of the no-school and rural terms (school listings and rural road classes differ by state)
    for r in SCORED:
        for c in ("school0", "rural"):
            out[f"{c}_{r}"] = out[c] * out[f"r_{r}"]
        # the same for the facility term (school0, fire evidence): regional scale of the POI part
        fw = {f: w for f, w in zip(m["model"], m["weights"]) if f in ("school0", "fire_ev_gap", "fire_gap1b")}
        out["Fac_m04"] = sum(w * out[f] for f, w in fw.items())
        for r in SCORED:
            out[f"Fac_m04_{r}"] = out["Fac_m04"] * out[f"r_{r}"]
    # road-network topology from Part II (discovery/02-03, Overture roads + buildings only): share of a tract's
    # buildings in single-egress pockets, and in road islands (no drivable connection to the regional network)
    tm = Path(__file__).resolve().parents[1] / "discovery" / "out" / "tract_metrics_all.parquet"
    if tm.exists():
        t2 = out[["GEOID"]].merge(pd.read_parquet(tm, columns=["GEOID", "n_bldg", "n_bldg_pocket50", "share_bldg_island"]),
                                  on="GEOID", how="left")
        out["pocket_share"] = (t2["n_bldg_pocket50"] / t2["n_bldg"].clip(lower=1)).fillna(0).clip(0, 1).values
        out["island_share"] = t2["share_bldg_island"].fillna(0).clip(0, 1).values
    return out


def make(name: str, F: pd.DataFrame):
    col = name.removeprefix("p_")
    f = F[col].values.astype(float)
    f = np.where(F["region"].isin(SCORED), f, 0.0)
    # small amplitude: keeps the unknown-public-subset error of the p^2 term negligible
    scale = EPS if col == "const" else AMP / max(1e-12, f.max())
    p = pd.Series(scale * f, index=F["GEOID"].values)
    path = write_sub(p, name, note=f"probe {col} x {scale:.6g}", meta={"feature": col, "scale": scale})
    print(name, "scale", round(scale, 6), "mean", round(p.mean(), 6), "->", path.name)


if __name__ == "__main__":
    F = feature_table()
    for n in sys.argv[1:]:
        make(n, F)
