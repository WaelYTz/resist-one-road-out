"""Feature ledger for docs/METHODOLOGY.md: every probed feature with its definition, code location, probe ID, implied
public moment, weight in each model and its value to the best model (predicted RMSE increase when it is left out).

Usage: python src/ledger.py   (writes docs/ledger.md)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit import N_PUB, probe_moments, solve  # noqa: E402
from lbcal import SCORED, SUBS, load_log  # noqa: E402
from probes import feature_table  # noqa: E402

DEF = {
    "const": ("constant 1 (anchor of the public mean)", "probes.py"),
    "r_eastern-ok": ("region indicator", "probes.py"),
    "r_maricopa-az": ("region indicator", "probes.py"),
    "r_northern-ca": ("region indicator", "probes.py"),
    "r_south-central-tx": ("region indicator (derived: const minus the other three, never probed)", "fit.py"),
    "T_sigob": ("first transport hinge: signed routes + 1–30 m band", "probes.py, cands.py"),
    "T_conc": ("hinge at x = 1, reference with route concurrency + boundary bands", "probes.py, routes4.py"),
    "T_conc_ctyok": ("T_conc with all OK county routes in the reference", "probes.py"),
    "T_ctyte_m15": ("hinge at x = 1.5, concurrency reference + OK tertiary county routes", "probes.py"),
    "T_ctyte_m2": ("hinge at x = 2 on the same reference", "probes.py"),
    "T_bc": ("hinge at x = 1, boundary-coverage reference", "probes.py, bcov.py"),
    "T_name": ("hinge at x = 1, local-name duplicate reference", "probes.py, routes5.py"),
    "T_name_m15": ("hinge at x = 1.5 on the local-name reference", "probes.py"),
    "D_conc": ("transport defined: R̂ > 50 m (divisor 3 instead of 2)", "probes.py"),
    "school0": ("no Overture school place", "probes.py, pois2.py"),
    "fire0": ("no Overture fire_department place", "probes.py"),
    "f1e0": ("Overture fire place but no EMS place", "probes.py"),
    "fire_ev_gap": ("misfiled fire-station evidence share", "probes.py, pois2.py"),
    "fire_gap1b": ("no fire place, strict evidence of a station", "probes.py, pois2.py"),
    "estab_hu03": ("establishment hinge, reference 0.03 × housing units", "probes.py"),
    "rural": ("strata urban/rural class = rural", "data.py"),
    "whp_rank": ("percentile rank of USFS wildfire-hazard potential", "probes.py"),
    "cvi_rank": ("percentile rank of the strata Climate Vulnerability Index", "probes.py"),
    "ems_ev_gap": ("misfiled EMS-station evidence (as fire_ev_gap)", "probes.py, pois2.py"),
    "school_ev_gap": ("misfiled school evidence (as fire_ev_gap)", "probes.py, pois2.py"),
    "T_m04_eastern-ok": ("m04 transport term in Eastern Oklahoma only (regional scale)", "probes.py"),
    "T_ctyte_h05": ("hinge at x = 0.5 on the ctyte reference", "probes.py"),
    "only_name": ("only the local-name reference sees a gap (hinge > 0.5)", "probes.py"),
    "all3_50": ("all three transport references see a gap (hinge > 0.5)", "probes.py"),
    "T_m04_rural": ("m04 transport term in rural tracts only (rural scale)", "probes.py"),
    "hosp1": ("Overture hospital place present", "probes.py"),
    "fac_struct": ("full facility term: school and fire expected gaps averaged over defined types, /2/(2 + D)", "probes.py"),
    "fire_eg": ("expected fire gap, missed stations ~ Poisson(area, population)", "probes.py"),
    "estab_c30": ("establishment gap in very sparse tracts: 1 - places / 30", "probes.py"),
    "estab_c100": ("1 - places / 100 (broader establishment reference)", "probes.py"),
    "fire_nb100": ("no Overture fire place in tract, one within 100 m outside it", "probes.py, fire3.py"),
    "fire_alt_esd": ("no fire place; ESD-named or fire_department-alternate place", "probes.py, fire3.py"),
    "water_only": ("the two open-water tracts (measures k, not a model term)", "probes.py"),
    "T_m04_maricopa-az": ("m04 transport term in Maricopa only (regional scale)", "probes.py"),
    "only_name_south-central-tx": ("only_name in south-central Texas only (regional scale)", "probes.py"),
    "two_of3": ("exactly two of the three transport references see a gap (hinge > 0.5)", "probes.py"),
    "partial_only": ("a partial transport gap only: some reference above 0.15, none above 0.5", "probes.py"),
    "school0_south-central-tx": ("school0 in south-central Texas only (regional scale)", "probes.py"),
    "partial_only_south-central-tx": ("partial_only in south-central Texas only", "probes.py"),
    "rural_south-central-tx": ("rural flag in south-central Texas only", "probes.py"),
    "rural_eastern-ok": ("rural flag in Eastern Oklahoma only", "probes.py"),
    "school0_maricopa-az": ("school0 in Maricopa only", "probes.py"),
    "b_nonms_share": ("share of Overture buildings from OpenStreetMap or Esri (not Microsoft)", "probes.py"),
    "pocket_share": ("share of the tract's buildings in single-egress pockets (Part II)", "probes.py"),
    "tribal": ("strata tribal-area flag", "probes.py"),
    "svi_rank": ("percentile rank of the strata Social Vulnerability Index", "probes.py"),
    "heat_rank": ("percentile rank of the strata summer heat days (epht_heat_days_summer)", "probes.py"),
    "D_noT": ("transport defined (first reference) with no estimated road gap", "probes.py"),
}
# directions of the gradient steps that are not combinations of the features (Table A2c); eigen-directions and
# LINE directions are described in step_rows()
DIR_DEF = {
    "divisor_nonT": "(1 − D_conc) × non-transport part of m13: 2 components instead of 3 where no highway",
    "log_density": "log10(1 + population / max(land km², 0.01))",
    "log_pop": "log10(1 + population)",
    "cal_yhat2": "ŷ² of m13: curvature of the calibration",
    "fire_civic": "expected fire gap at towns and civic anchors with no fire evidence within 3–5 km",
    "fire_settle": "expected fire gap at settlements (≥ 150 buildings) with no fire evidence within 3 km",
    "cbp_bq": "establishment gap: places sparse against BrightQuery-registered places",
    "cbp_blg": "establishment gap: large buildings, few places (urban or special-use tracts)",
    # probed at m18 (30-31 Oct); a bundle is one probe of several same-sign candidates (subs/q_m18_<name>.json)
    "school_sites": "expected school gap at towns and settlements with no Overture school place within 3 km",
    "roads": "bundle of five road-reference variants: frontage roads beside signed freeways, signed km 30–80 m "
             "outside the tract, county roads named '<Name> Highway', unsigned route designations, long boundary runs",
    "cbpb": "bundle of three establishment-gap variants: places against multi-storey office stock, against large "
            "buildings with no place inside, and against OSM commercial / industrial buildings",
    "c30fac0": "very few places and no facility of any type listed (the establishment half then counts double)",
    "fireb": "bundle: tracts with no fire evidence far from any station, and civic anchors over 3 km from every station",
    "bnd_unsrural": "unsigned highway-class roads along the tract boundary, rural tracts only",
    "bnd_side30": "signed-road copies 15–30 m outside the tract boundary",
    "rucc": "rural–urban continuum code of the county (strata column rucc_2023)",
}


def pred(F, mom, feats):
    return solve(F, mom, feats)[1]


def step_rows(log) -> list[str]:
    """Table A2c: the coefficient c_k of every direction in every gradient-step model (grad_step or multi_step)."""
    zid = dict(zip(log["name"], log["zindi_id"]))
    scored = set(log.dropna(subset=["public_score"])["name"])
    rows = ["| model | direction | probe | what the direction is | c_k |", "|---|---|---|---|---|"]
    for n in log["name"]:
        sp = SUBS / f"{n}.json"
        spec = json.loads(sp.read_text()) if sp.exists() else {}
        g = spec.get("grad_step") or spec.get("multi_step")
        if not g:
            continue
        tag = n.split("_")[0] + ("" if n in scored else " (not yet scored)")
        for probe, c in zip(g["probes"], g["c"]):
            if probe.startswith("LINE:"):                   # LINE:A:B:T = two scored models, A = B + T·d
                _, a, b, t = probe.split(":")
                d, z = "LINE", ""
                what = (f"the line from {b.split('_')[0]} through {a.split('_')[0]} ({a.split('_')[0]} = "
                        f"{b.split('_')[0]} + {t}·d, from the two model scores); c is a multiple of d")
            else:
                k = json.loads((SUBS / f"{probe}.json").read_text())["dir"]
                z = zid.get(probe, "")
                z = z if isinstance(z, str) else ""
                if str(k).isdigit():
                    d, what = f"d{k}", "eigen-direction: a combination of the 28 features (P3)"
                else:
                    d, what = f"`{k}`", DIR_DEF.get(k, f"outside the features; see subs/{probe}.json")
            rows.append(f"| {tag} | {d} | {z} | {what} | {c:+.5f} |")
    return rows


def main():
    F = feature_table()
    mom = probe_moments(F)
    log = load_log().dropna(subset=["public_score"])
    models = [r for r in log["name"] if (SUBS / f"{r}.json").exists() and "model" in json.loads((SUBS / f"{r}.json").read_text())]
    specs = {m: json.loads((SUBS / f"{m}.json").read_text()) for m in models}
    best = min(models, key=lambda m: float(log.loc[log["name"] == m, "public_score"].iloc[0]))
    bf = specs[best]["model"]
    base = pred(F, mom, bf)
    zid = {json.loads((SUBS / f"{n}.json").read_text()).get("feature"): z for n, z in zip(log["name"], log["zindi_id"])
           if (SUBS / f"{n}.json").exists()}
    short = [m.split("_")[0] for m in models]
    sb = short[models.index(best)]
    # two tables, so that neither is wider than the page: A2a what each feature is, A2b its weight in every model
    defs = ["| feature | definition (code: `src/probes.py` unless named) | probe | mean_Pub(f·y), water excluded |",
            "|---|---|---|---|"]
    wts = ["| feature | " + " | ".join(short) + " | RMSE rise if dropped |", "|---|" + "---|" * len(models) + "---|"]
    for f in DEF:
        if f not in mom:
            continue
        ws = []
        for m in models:
            d = dict(zip(specs[m]["model"], specs[m]["weights"]))
            ws.append(f"{d[f]:+.3f}" if f in d else "")
        val = ""
        if f in bf and not f.startswith("r_"):
            val = f"+{pred(F, mom, [g for g in bf if g != f]) - base:.5f}"
        z = zid.get(f, "") if isinstance(zid.get(f, ""), str) else ""
        extra = [c.strip() for c in DEF[f][1].split(",") if c.strip() != "probes.py"]
        where = f" (`{'`, `'.join(extra)}`)" if extra else ""
        defs.append(f"| `{f}` | {DEF[f][0]}{where} | {z} | {mom[f]:.5f} |")
        if any(ws):
            wts.append(f"| `{f}` | " + " | ".join(ws) + f" | {val} |")
    # the leave-one-out column refits m12's terms by least squares; for a blend that fit is not the blend itself
    same = [m for m in models if m != best and set(specs[m]["model"]) == set(bf) and "blend_of" not in specs[m]
            and specs[m].get("fit") != "eb"]
    fit_of = (f"the least-squares fit on {best}'s {len(bf)} terms ({base:.5f}, the predicted RMSE of "
              f"{same[0]}, which has the same terms; {best} itself, a blend, was predicted at {specs[best]['pred_rmse']:.5f})"
              if "blend_of" in specs[best] and same else f"{best} ({base:.5f})")
    full = load_log()                                       # A2c also lists step models built but not yet scored
    steps = [n for n in full["name"] if (SUBS / f"{n}.json").exists()
             and {"grad_step", "multi_step"} & set(json.loads((SUBS / f"{n}.json").read_text()))]
    c0 = "const"
    head = (f"Generated by `src/ledger.py`. **A2a** defines every probed feature, with its probe submission and the "
            f"public average mean_Pub(f·y) that the probe implies. These are the averages the fit uses: over the public "
            f"tracts other than the open-water one (METHODOLOGY P1), so each is lower than the Appendix A value by "
            f"{1 / N_PUB:.6f} × the feature's mean on the two open-water tracts ({c0}: {mom[c0]:.5f} here, "
            f"{mom[c0] + 1 / N_PUB:.5f} in Appendix A). **A2b** gives the weight of each feature in every model with fitted weights ({short[0]}–{sb}; "
            f"{sb}'s are the weights of the linear model equivalent to the blend). Its last column is how much the "
            f"predicted public RMSE of {fit_of} rises when that feature is left out and the rest refitted. Features "
            f"never used in a model appear in A2a only. **A2c** gives the step coefficients of the gradient-step "
            f"models ({', '.join(s.split('_')[0] for s in steps)}), which keep their base model and add Σ c_k·v_k; each "
            f"direction v_k has root-mean-square about 1 over the scored tracts (0.93–1.00 after the cut at 0 where "
            f"the base predicts below 0.02), except LINE. m15–m17 average global fits "
            f"over all probed features (METHODOLOGY §7.4) and are therefore not in A2b.\n\n")
    body = ("**Table A2a. Probed features**\n\n" + "\n".join(defs) + "\n\n**Table A2b. Weights per model**\n\n"
            + "\n".join(wts) + "\n\n**Table A2c. Step coefficients**\n\n" + "\n".join(step_rows(full)) + "\n")
    (Path(__file__).resolve().parents[1] / "docs" / "ledger.md").write_text(head + body, encoding="utf-8")
    print(f"{len(defs) - 2} features ({len(wts) - 2} in a model) -> docs/ledger.md")


if __name__ == "__main__":
    main()
