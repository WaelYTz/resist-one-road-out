"""Recompute every headline number of the write-up from discovery/out and compare it with the published value.

Each check reads an output table written by the numbered scripts (01-23, 07b), recomputes the number and compares it
at the precision it is printed with in FINDINGS.md (§ given per check). Prints PASS / FAIL per check and a total;
exits 1 if any check fails. Runs in a few seconds and needs only pandas.
Usage: python -I discovery/verify_findings.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent / "out"
results = []


def check(name, value, expected, decimals=0, where=""):
    ok = round(float(value), decimals) == round(float(expected), decimals)
    results.append(ok)
    shown = f"{value:,.{decimals}f}"
    print(f"{'PASS' if ok else 'FAIL'}  {name:62s} {shown:>14s}  published {expected:,.{decimals}f}  ({where.replace('§', 'sec. ')})")


def main():
    # §1, §4.2: pockets, buildings and residents behind one segment
    reg = pd.read_csv(OUT / "pocket_summary_by_region.csv")
    tm = pd.read_parquet(OUT / "tract_metrics_all.parquet")
    check("single-egress pockets", reg.pockets.sum(), 13775, 0, "§4.2")
    check("buildings in pockets", reg.bldg.sum(), 1562885, 0, "§4.2")
    check("residents in pockets", reg.residents.sum(), 2884039, 0, "§4.2")
    check("share of residents in pockets, %", 100 * reg.residents.sum() / tm.pop_total.sum(), 7.13, 2, "§4.2")

    # §1, §4.3: wildfire-hazard gradient (residents in pockets >= 50 buildings, pooled WHP quartiles)
    sr = pd.read_csv(OUT / "strata_rates.csv")
    q = sr[(sr.metric == "pocket50") & (sr.group == "whp_q")].set_index("level")
    check("WHP Q4: residents in pockets, %", 100 * q.loc["Q4", "rate"], 10.15, 2, "§1")
    check("WHP Q1: residents in pockets, %", 100 * q.loc["Q1", "rate"], 3.28, 2, "§1")
    check("WHP Q4 / Q1 ratio (crude)", q.loc["Q4", "rate"] / q.loc["Q1", "rate"], 3.10, 2, "§1, §4.4")

    # §4.4: adjusted Mantel-Haenszel ratios with county-block bootstrap CIs
    ar = pd.read_csv(OUT / "adjusted_ratios.csv")
    sel = (ar.metric == "pocket50") & (ar.method == "MH") & (ar.quartiles == "pooled quartiles") \
        & (ar.ci == "county-block bootstrap")
    for adj, (r, lo, hi) in {"region x rural": (3.31, 2.29, 4.87),
                             "region x rural x density": (1.71, 1.23, 2.52),
                             "county": (5.25, 3.82, 7.27)}.items():
        row = ar[sel & (ar.adjusted_for == adj)].iloc[0]
        check(f"MH ratio adjusted for {adj}", row.ratio, r, 2, "§4.4")
        check(f"  lower CI bound ({adj})", row.ci_lo, lo, 2, "§4.4")
        check(f"  upper CI bound ({adj})", row.ci_hi, hi, 2, "§4.4")

    # §4.10: external validation (random WHP-Q4 sample; resolved pockets only)
    ov = pd.read_csv(OUT / "official_validation.csv")
    rq = ov[ov["sample"] == "random_q4"]
    osm = rq[rq.osm_class.isin(["a", "b", "c"])]
    check("OSM: random high-hazard pockets resolved", len(osm), 33, 0, "§4.10")
    check("OSM: no public second road in OSM either", osm.osm_class.isin(["a", "c"]).sum(), 29, 0, "§4.10")
    check("OSM: Overture gap (second road only in OSM)", (osm.osm_class == "b").sum(), 4, 0, "§4.10")
    off = rq[rq.off_class.isin(["A_off", "B_off", "C_off"])]
    check("HPMS: pockets resolved", len(off), 33, 0, "§4.10")
    check("HPMS: no officially public second exit", off.off_class.isin(["A_off", "C_off"]).sum(), 31, 0, "§4.10")
    check("OSM: strictly single access (class a)", (osm.osm_class == "a").sum(), 22, 0, "§1, §4.10")
    kb, nb_ = (osm.osm_class == "b").sum(), len(osm)          # Wilson 95% interval of the Overture-gap share
    z, ph = 1.959964, kb / nb_
    mid, half = (ph + z * z / (2 * nb_)) / (1 + z * z / nb_), z * ((ph * (1 - ph) + z * z / (4 * nb_)) / nb_) ** 0.5 / (1 + z * z / nb_)
    check("  Overture-gap share: lower Wilson bound, %", 100 * (mid - half), 5, 0, "cover, §1, §4.10")
    check("  Overture-gap share: upper Wilson bound, %", 100 * (mid + half), 27, 0, "cover, §1, §4.10")
    sp = pd.read_csv(OUT / "osm_slow_pockets.csv")       # 07b: the six slowest-clearance pockets outside the sample
    check("OSM, six slowest unsampled pockets: no public second road", sp.osm_class.isin(["a", "c"]).sum(), 5, 0, "§2")

    # §1, §4.7: routing islands that reconnect only through the classes the roads layer drops (22_burdens.py table)
    ic = pd.read_csv(OUT / "island_categories.csv")
    check("routing islands created by the class filter", ic.islands[ic.category == "class_filter"].sum(), 9138, 0,
          "§1, §4.7")

    # §4.11: who is affected (ACS 2020-2024)
    ac = pd.read_csv(OUT / "acs_evacuation.csv")
    a65 = ac[(ac.scope == "all tracts") & (ac.variable == "age65plus") & (ac.measure == "ratio")
             & (ac.group == "pocket/all")].iloc[0]
    check("65+ share, pocket residents / all residents", a65.value, 1.12, 2, "§4.11")

    # §4.11: mobile-home parks behind one link vs buildings (22_burdens.py)
    pk = pd.read_csv(OUT / "parks_summary.csv")
    m = pk[(pk.part == "parks") & (pk.group == "mobile_home_park") & (pk.whp_q == "all") & (pk["where"] == "pocket")].iloc[0]
    check("mobile-home parks in pockets / buildings in pockets", m.ratio_vs_buildings, 2.6, 1, "§1, §4.11")

    # §4.12c: a fourth component egress_gap at weight 1/4, m14 as the stand-in (21_egress_component.py)
    ec = pd.read_csv(OUT / "egress_component.csv").set_index(["weight", "scope", "measure"]).value
    check("egress component, weight 1/4: worst-decile tracts replaced", ec[("1/4", "pooled", "changed_tracts")], 277, 0,
          "§1, §4.12c")
    check("  pocket residents in the worst decile, %, weight 1/4",
          100 * ec[("1/4", "pooled", "pocket_residents_share_in_worst_decile")], 25.4, 1, "§1, §4.12c")

    # §4.13: recent wildfire history (MH pooled over WHP quartiles)
    fh = pd.read_csv(OUT / "fire_history.csv")
    f = fh[(fh.exposure == "burned15") & (fh.whp_q == "MH pooled over WHP quartiles")].iloc[0]
    check("burned since 2015: pocket vs same-hazard residents", f.ratio, 1.15, 2, "§4.13")

    # §4.13b: CAL FIRE damage inspections (external), destroyed share pocket vs other, same incident and tract
    dn = pd.read_csv(OUT / "dins_pockets.csv")
    r = dn[(dn.subset == "all structures") & (dn.measure == "mh_rr_incident_tract")].iloc[0]
    check("DINS: destroyed, pocket vs other, same incident x tract (RR)", r.value, 0.89, 2, "§4.13b")

    # §5b: action list
    al = pd.read_csv(OUT / "action_list_full.csv", dtype={"county_fips": str})
    check("action list: high-hazard single-exit pockets", len(al), 5095, 0, "§5b")
    check("action list: residents (thousands)", al.est_pop.sum() / 1000, 825, 0, "§5b")
    check("action list: counties", al.county_fips.nunique(), 195, 0, "§5b")
    check("action list: pockets holding a care home", (al.n_care_homes > 0).sum(), 72, 0, "§2, §5b")

    # §2: consequences (20_consequences.py): clearance bound, dispatch distance, fire-code screen
    C = OUT / "consequences"
    cl = pd.read_csv(C / "action_list_clearance.csv")
    slow = cl[cl.clear_min_mid > 60]
    check("clearance: action-list pockets > 1 h (1.7 veh/household)", len(slow), 12, 0, "§2")
    check("clearance: residents behind them (thousands)", slow.est_pop.sum() / 1000, 26.5, 1, "§2")
    pc = pd.read_csv(C / "pocket_consequences.csv")
    reached = pc.d_road_gate_km < float("inf")       # pockets with no road path to any station are left out
    check("dispatch: pocket residents > 5 road miles from a station", pc.est_pop[reached & (pc.d_road_gate_km > 8.04672)].sum(),
          338640, 0, "§2")
    check("dispatch: fire stations inside pockets", pc.stations_inside.sum(), 99, 0, "§2")
    ifc = pd.read_csv(C / "ifc_d107_screen.csv").set_index(["scope", "proxy"])
    row = ifc.loc[[i for i in ifc.index if "Q4" in i[0] and i[1] == "ACS housing units"][0]]
    check("IFC D107.1 screen: WHP-Q4 pockets > 30 housing units", row.pockets, 4987, 0, "§2")
    check("IFC D107.1 screen: residents in them", row.residents, 942358, 0, "§2")

    # ---- every other number on the cover of the Discovery PDF and in the §1 summary (added 31 Oct) ----
    cr = ar[(ar.metric == "pocket50") & (ar.method == "crude") & (ar.quartiles == "pooled quartiles")
            & (ar.ci == "county-block bootstrap")].iloc[0]
    check("crude WHP Q4 / Q1: lower county-block CI bound", cr.ci_lo, 2.35, 2, "cover, §1")
    check("  upper county-block CI bound", cr.ci_hi, 4.63, 2, "cover, §1")
    br = pd.read_csv(OUT / "burden_ratios_cb.csv")

    def burden(measure, comparison):
        return br[(br.measure == measure) & (br.comparison == comparison)].iloc[0]
    for comp, val in (("SVI-HT Q5 vs SVI-HT Q1", 2.5), ("tribal vs non-tribal", 2.0), ("WHP Q4 vs WHP Q1", 3.9),
                      ("rural vs urban", 3.2)):
        check(f"routing-island residents, {comp}", burden("routing-island residents", comp).ratio, val, 1, "cover, §1, §4.7")
    rr = burden("pocket residents", "rural WHP Q4 vs rural WHP Q1-Q3")
    check("inside rural tracts: WHP Q4 vs Q1-Q3 (no gradient)", rr.ratio, 0.96, 2, "cover, §1, §4.4")
    check("  upper county-block CI bound", rr.ci_hi, 1.22, 2, "§1, §4.4")
    check("inside urban tracts: WHP Q4 vs Q1", burden("pocket residents", "urban WHP Q4 vs urban WHP Q1").ratio,
          2.96, 2, "§1, §4.4")
    cf = pd.read_csv(OUT / "class_filter_share.csv").set_index(["group", "level"])
    check("second exit only in the dropped classes, WHP Q4 pocket residents, %", 100 * cf.share[("whp_top", "Q4")],
          17.5, 1, "cover, §1")
    check("  lower CI bound, %", 100 * cf.ci_lo[("whp_top", "Q4")], 15.8, 1, "§1")
    check("  upper CI bound, %", 100 * cf.ci_hi[("whp_top", "Q4")], 19.2, 1, "§1")
    check("  same, WHP Q1-Q3, %", 100 * cf.share[("whp_top", "Q1-Q3")], 12.4, 1, "§1")
    check("  same, all pocket residents, %", 100 * cf.share[("all", "all")], 14.1, 1, "§1, §3")
    check("routing islands, all", ic.islands.sum(), 9283, 0, "cover, §1, §4.7")
    check("  share created by the class filter, %",
          100 * ic.islands[ic.category == "class_filter"].sum() / ic.islands.sum(), 98.4, 1, "cover, §1")
    ch = burden("care_homes in pockets, share", "WHP Q4 vs Q1")
    check("care homes behind one link, WHP Q4 vs Q1 (crude)", ch.ratio, 4.9, 1, "cover, §1")
    check("  lower county-block CI bound", ch.ci_lo, 2.9, 1, "§1")
    check("  upper county-block CI bound", ch.ci_hi, 9.1, 1, "§1")
    fa = pd.read_csv(OUT / "facility_adjusted_cb.csv").set_index(["group", "adjusted_for"])
    for (grp, adj_), (r_, lo_, hi_) in {("care_homes", "region x rural"): (4.7, 1.7, 11.7),
                                        ("care_homes", "region x rural x density"): (2.0, 0.7, 6.4),
                                        ("care_homes", "region"): (4.9, 2.1, 10.8),
                                        ("emergency", "region"): (5.4, 2.2, 15.8),
                                        ("emergency", "region x rural"): (3.4, 1.3, 10.9),
                                        ("emergency", "region x rural x density"): (0.5, 0.2, 15.2),
                                        ("schools_childcare", "region"): (2.8, 1.6, 4.9),
                                        ("schools_childcare", "region x rural"): (3.0, 1.7, 5.7),
                                        ("schools_childcare", "region x rural x density"): (1.4, 0.6, 10.2)}.items():
        f_ = fa.loc[(grp, adj_)]
        check(f"{grp}, MH adjusted for {adj_}", f_.ratio, r_, 1, "cover, §1, §4.6")
        check("  lower county-block CI bound", f_.ci_lo, lo_, 1, "§1, §4.6")
        check("  upper county-block CI bound", f_.ci_hi, hi_, 1, "§1, §4.6")
    check("care homes in tracts with residents (adjusted ratios)", fa.loc[("care_homes", "region x rural"), "facilities"],
          10954, 0, "§4.6")
    e65 = ac[(ac.scope == "all tracts") & (ac.variable == "age65plus") & (ac.measure == "est_persons")
             & (ac.group == "pocket residents")].iloc[0]
    check("pocket residents aged 65+ (thousands, ACS est.)", e65.value / 1000, 486, 0, "cover, §1, §4.11")
    tb = burden("residents of one-exit settlements", "tribal vs non-tribal")
    check("tribal tracts: residents in one-exit settlements, ratio", tb.ratio, 2.48, 2, "cover, §1")
    check("  lower county-block CI bound", tb.ci_lo, 1.06, 2, "§1")
    st = pd.read_csv(OUT / "strata_ratios.csv").set_index(["metric", "comparison"])
    cp = pd.read_csv(OUT / "coverage_proxy_summary.csv")
    sp_ = cp[(cp.scope == "WHP Q4 tracts") & (cp.pocket_bin == "spearman(pocket_share, km_all_per_1000res)")].iloc[0]
    check("WHP Q4: Spearman(pocket share, road km per 1,000 residents)", sp_.median_km_major,   # rho, in this column
          0.006, 3, "cover, §1, §4.12")                                                     # on Spearman rows
    check("residents of WHP-Q4 tracts behind one link (millions)",
          st.affected_a[("pocket50", "wildfire hazard (WHP) Q4 vs Q1, pooled quartiles")] / 1e6, 1.0, 1, "cover, §1")
    check("tribal tracts: residents in pockets, ratio", st.ratio[("pocket50", "tribal vs non-tribal")], 0.72, 2,
          "cover, §4.3")
    check("SVI Q5 vs Q1: residents in pockets, ratio", st.ratio[("pocket50", "SVI Q5 (most vulnerable) vs Q1")],
          0.58, 2, "cover, §1")
    check("worst decile today (m14): tracts", ec[("today", "pooled", "worst_decile_tracts")], 977, 0, "cover, §4.12c")
    check("  pocket residents in it today, %", 100 * ec[("today", "pooled", "pocket_residents_share_in_worst_decile")],
          10.6, 1, "cover, §4.12c")
    check("  all residents in it, today, %", 100 * ec[("today", "pooled", "all_residents_share_in_worst_decile")],
          8.6, 1, "cover, §4.12c")
    check("  all residents in it, weight 1/4, %", 100 * ec[("1/4", "pooled", "all_residents_share_in_worst_decile")],
          8.9, 1, "cover, §4.12c")
    for mdl, (hi_, lo_) in {"m11_pocket": (0.093, 0.083), "m14_grad": (0.086, 0.085)}.items():
        bs = pd.read_csv(OUT / f"blindspot_{mdl}.csv")
        bq = bs[(bs.scope == "WHP Q4 tracts") & (bs.measure == "mean_pred_gap")].set_index("level").value
        check(f"{mdl}: WHP-Q4 tracts > 20% in pockets, mean predicted gap", bq[">20%"], hi_, 3, "cover, §1, §4.12b")
        check(f"{mdl}: WHP-Q4 tracts with none, mean predicted gap", bq["0%"], lo_, 3, "cover, §1, §4.12b")
    Af = pd.concat([pd.read_csv(C / f"{r}_dispatch_affected.csv") for r in
                    ("eastern-ok", "eastern-wa", "maricopa-az", "northern-ca", "south-central-tx")], ignore_index=True)
    check("dispatch: residents outside whose nearest station is in a pocket", Af["pop"].sum(), 267343, 0, "cover, §2")
    fin = Af[Af.d_after_km < float("inf")]

    def wq(x, w, q_):
        o = x.values.argsort()
        cw = w.values[o].cumsum() / w.sum()
        return x.values[o][cw.searchsorted(q_)]
    check("  their median road km to the nearest station, now", wq(fin.d_before_km, fin["pop"], 0.5), 3.5, 1, "§2")
    check("  same with the pocket's link blocked", wq(fin.d_after_km, fin["pop"], 0.5), 6.5, 1, "cover, §2")

    n, k = len(results), sum(results)
    print(f"\n{'PASS' if k == n else 'FAIL'} {k}/{n}")
    sys.exit(0 if k == n else 1)


if __name__ == "__main__":
    main()
