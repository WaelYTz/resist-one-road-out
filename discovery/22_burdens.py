"""Who carries the burden: mobile-home and RV parks behind one link, and county-block CIs for the burden ratios.

Part 1, parks (Overture places, systematic count). A place counts as
  mobile-home park  categories.primary == mobile_home_park, or a name such as "... Mobile Home Park / Community /
                    Village / Estates", "Manufactured Home Community", "Trailer Park / Court / Village", "MHP",
                    "Mobile Home & RV Park" when its primary category is a residential, park or lodging type
                    (NAME_OK_CATS below: dealers, repair, transport, insurance and the like are never counted);
  RV park / campground  categories.primary in (rv_park, campground), or a name "RV Park / Resort / Village / Ranch /
                    Campground ..." under the same category rule, and not already a mobile-home park.
Confidence >= 0.5 and de-duplicated on (lower-cased name, group, 200 m grid cell), as in 05_pocket_facilities.py.
Each park attaches to its nearest drivable segment within 150 m (the building rule of 02_egress.py) and counts as
  in a pocket   that segment's graph edge lies in a single-egress pocket of >= 50 buildings with a real exit;
  in an island  that segment belongs to an interior routing island (01_islands.py, any island category).
Baseline: the share of on-network buildings (n_bldg - n_bldg_far150) in pockets / in islands, same WHP quartile.
Ratio = park share / building share.

Part 2, county-block CIs for ratios that so far had tract-bootstrap or Wilson intervals only (FINDINGS §1 table):
  care homes, emergency facilities, schools and child care in pockets, WHP Q4 vs Q1 (05's groups and rules);
  residents of whole settlements with one exit (est_pop_cluster_1exit): WHP Q4 vs Q1-Q3, WHP Q4 vs Q1, tribal vs not;
  routing-island residents (est_pop_island): SVI housing-type/transport Q5 vs Q1, rural vs urban, tribal vs not;
  pocket residents inside rural tracts (WHP Q4 vs Q1-Q3) and inside urban tracts (WHP Q4 vs Q1).
Part 3, island categories: routing islands per region and category (01_islands.py), as a small committed table.
Part 4, the facility ratios (WHP Q4 vs Q1) adjusted as the residents' ratio is in 14_adjusted.py: Mantel-Haenszel over
  region, region x rural class and region x rural class x density tercile (facilities in tracts with residents only),
  with the same county-block replicates.
Counties are resampled with replacement within region, all their tracts (and the facilities / parks in them) kept;
B = 2000, numpy default_rng(20261029); percentile 95% intervals.

Inputs : challenge files via common.p(), discovery/cache/<region>_bldg.npz and _seg.npz (01_islands.py),
         discovery/out/<region>_islands.parquet, discovery/out/tract_metrics_all.parquet
Outputs: discovery/out/parks_pockets.csv          one row per park (group, region, GEOID, whp_q, in_pocket50, ...)
         discovery/out/parks_summary.csv          park and building shares in pockets / islands by WHP quartile, CIs
         discovery/out/burden_ratios_cb.csv       county-block CIs for the facility, settlement and island ratios
         discovery/out/island_categories.csv      islands, buildings and residents per region x island category
         discovery/out/facility_adjusted_cb.csv   facility ratios WHP Q4 vs Q1, crude and Mantel-Haenszel adjusted
Usage  : python -I discovery/22_burdens.py        (about 2 minutes: rebuilds the drivable graph per region)
"""
from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python -I drops the script directory from sys.path
from common import CACHE, OUT, REGIONS, assign_points_to_tracts, con, load_tracts, log, p, region_outline, xy_to5070

eg = importlib.import_module("02_egress")
fac = importlib.import_module("05_pocket_facilities")

SEED, B = 20261029, 2000
MIN_POCKET_BLDG = 50
MH_CATS = {"mobile_home_park"}
RV_CATS = {"rv_park", "campground"}
NAME_OK_CATS = {"park", "accommodation", "property_management", "real_estate_service", "real_estate_agent",
                "apartments", "condominium", "hotel", "motel", "resort", "lodge", "cabin", "inn",
                "holiday_rental_home", "landmark_and_historical_building", "community_services_non_profits",
                "mobile_home_park", "rv_park", "campground"}
MH_NAME = re.compile(
    r"\b(?:mobile\s*home|manufactured\s+(?:home|housing))s?\s+(?:park|community|communities|village|estates|court|"
    r"ranch|resort|manor|lodge|haven|terrace|gardens|living)\b"
    r"|\b(?:mobile|trailer)\s+(?:park|village|estates|manor|court|ranch|haven|terrace|lodge|city)\b"
    r"|\bmhp\b|\bmobile\s+home\s*(?:&|and)\s*rv\b", re.I)
RV_NAME = re.compile(r"\b(?:rv|r\.v\.)\s*(?:park|resort|village|ranch|campground|camp|court|haven|estates|"
                     r"community|lodge|retreat)\b", re.I)


def classify(df: pd.DataFrame) -> pd.Series:
    nm = df.name.fillna("")
    ok = df.cat.isin(NAME_OK_CATS)
    mh = df.cat.isin(MH_CATS) | (ok & nm.str.contains(MH_NAME))
    rv = ~mh & (df.cat.isin(RV_CATS) | (ok & nm.str.contains(RV_NAME)))
    return pd.Series(np.select([mh, rv], ["mobile_home_park", "rv_park_campground"], ""), index=df.index)


def run_region(region, whp_cut):
    c = con()
    tr, tg = load_tracts(region)
    region_poly, pieces = region_outline(tg)
    st = pd.read_parquet(p(region, "strata"), columns=["GEOID", "usfs_WHP_mean"])
    st["GEOID"] = st.GEOID.astype(str)
    tr = tr.merge(st, on="GEOID", how="left")
    G = eg.build_graph(c, region, "roads", None, "d", region_poly, pieces)
    Bz = np.load(CACHE / f"{region}_bldg.npz")
    bx, by, bseg = Bz["x"].astype(np.float64), Bz["y"].astype(np.float64), Bz["seg"]
    batt = eg.attach_buildings(G, bx, by, bseg)
    pu = np.where(batt >= 0, G["pocket"][G["eu"][np.maximum(batt, 0)]], -1)
    pv = np.where(batt >= 0, G["pocket"][G["ev"][np.maximum(batt, 0)]], -1)
    bpocket = np.where(pu >= 0, pu, pv)
    psize = np.bincount(bpocket[bpocket >= 0], minlength=int(G["pocket"].max()) + 1)
    u, v = G["u"], G["v"]
    pc = np.where(G["pocket"][u] >= 0, G["pocket"][u], G["pocket"][v])
    att = (G["core"][u] ^ G["core"][v]) & (pc >= 0) & ~G["virtual"]
    has_real_exit = np.zeros(len(psize), bool)
    has_real_exit[np.unique(pc[att])] = True
    S = np.load(CACHE / f"{region}_seg.npz")
    island_comps = set(pd.read_parquet(OUT / f"{region}_islands.parquet", columns=["comp_id"]).comp_id.astype(int))
    seg_island = np.isin(S["comp"], list(island_comps))
    assert len(seg_island) == len(G["geoms"]), "segment cache out of step with the graph"

    cats = ",".join(f"'{k}'" for k in sorted(set(fac.CAT2GROUP) | NAME_OK_CATS | MH_CATS | RV_CATS))
    poi = c.execute(f"""SELECT id, names.primary AS name, categories.primary AS cat, confidence,
                               ST_X(geometry) x, ST_Y(geometry) y
                        FROM '{p(region, 'pois')}' WHERE categories.primary IN ({cats}) AND confidence >= 0.5
                        ORDER BY id""").fetchdf()
    poi["group"] = poi.cat.map(fac.CAT2GROUP)
    park = classify(poi)
    is_park = (park != "") & poi.group.isna()          # facility categories stay facilities (05's counts)
    poi.loc[is_park, "group"] = park[is_park]
    poi = poi[poi.group.notna()].reset_index(drop=True)
    px, py = xy_to5070(poi.x.values, poi.y.values)
    gx, gy = np.floor(px / 200), np.floor(py / 200)
    key = poi.name.fillna("").str.lower().str.strip()
    # facilities: 05's key (name, category, cell); parks: (name, group, cell), so one park listed as both
    # mobile_home_park and rv_park is counted once
    dkey = np.where(poi.group.isin(["mobile_home_park", "rv_park_campground"]), poi.group, poi.cat)
    keep = ~pd.DataFrame({"k": key, "c": dkey, "x": gx, "y": gy}).duplicated()
    poi, px, py = poi[keep.values].reset_index(drop=True), px[keep.values], py[keep.values]
    tree = shapely.STRtree(G["geoms"])
    (qq, tt), _ = tree.query_nearest(shapely.points(px, py), max_distance=150.0, return_distance=True,
                                     all_matches=False)
    pseg = np.full(len(poi), -1, np.int64)
    pseg[qq] = tt
    patt = eg.attach_buildings(G, px, py, pseg)
    qu = np.where(patt >= 0, G["pocket"][G["eu"][np.maximum(patt, 0)]], -1)
    qv = np.where(patt >= 0, G["pocket"][G["ev"][np.maximum(patt, 0)]], -1)
    ppocket = np.where(qu >= 0, qu, qv)
    poi["region"] = region
    poi["on_network"] = patt >= 0
    poi["pocket_bldg"] = np.where(ppocket >= 0, psize[np.maximum(ppocket, 0)], 0)
    poi["in_pocket50"] = (poi.pocket_bldg >= MIN_POCKET_BLDG) & np.where(
        ppocket >= 0, has_real_exit[np.maximum(ppocket, 0)], False)
    poi["in_island"] = (pseg >= 0) & seg_island[np.maximum(pseg, 0)]
    t = assign_points_to_tracts(px, py, tg)
    poi["GEOID"] = np.where(t >= 0, tr.GEOID.values[np.maximum(t, 0)], None)
    poi = poi.merge(tr[["GEOID", "usfs_WHP_mean"]], on="GEOID", how="left")
    poi["whp_q"] = pd.cut(poi.usfs_WHP_mean, whp_cut, labels=["Q1", "Q2", "Q3", "Q4"], include_lowest=True)
    log(region, {g: int(n) for g, n in poi.group.value_counts().items()},
        "parks in pockets", int(poi.in_pocket50[poi.group.isin(["mobile_home_park", "rv_park_campground"])].sum()))
    return poi


class CountyBoot:
    """County-block bootstrap on county-level sums: counties drawn with replacement within region."""

    def __init__(self, tm: pd.DataFrame):
        cty = (tm.region + "|" + tm.GEOID.str[:5]).values
        self.codes, self.uniq = pd.factorize(pd.Series(cty), sort=True)
        reg = pd.Series(self.uniq).str.split("|").str[0].values
        rng = np.random.default_rng(SEED)
        nC = len(self.uniq)
        W = np.zeros((B, nC))
        for r in np.unique(reg):
            ids = np.flatnonzero(reg == r)
            draws = rng.integers(0, len(ids), (B, len(ids)))
            for b in range(B):
                W[b] += np.bincount(ids[draws[b]], minlength=nC)
        self.W = W
        self.code_of = {k: i for i, k in enumerate(self.uniq)}

    def county_codes(self, region, geoid):
        """County code of each point from its region and tract GEOID (tracts without residents included)."""
        return np.array([self.code_of[f"{r}|{g[:5]}"] for r, g in zip(region, geoid)], np.int64)

    def sums(self, codes, values):
        return np.bincount(codes, weights=values, minlength=len(self.uniq))

    def ratio(self, codes, numA, denA, numB, denB):
        """Point estimate and percentile CI of (sum numA / sum denA) / (sum numB / sum denB)."""
        s = [self.sums(codes, x) for x in (numA, denA, numB, denB)]
        rep = [self.W @ x for x in s]
        with np.errstate(divide="ignore", invalid="ignore"):     # a zero reference rate gives inf (undefined)
            est = (s[0].sum() / s[1].sum()) / (s[2].sum() / s[3].sum())
            r = (rep[0] / rep[1]) / (rep[2] / rep[3])
        r = r[np.isfinite(r)]
        lo, hi = np.percentile(r, [2.5, 97.5]) if len(r) else (np.nan, np.nan)
        return est, lo, hi, len(r)


def main():
    tm = pd.read_parquet(OUT / "tract_metrics_all.parquet")
    q = tm.usfs_WHP_mean.quantile([0.25, 0.5, 0.75]).values
    whp_cut = [-np.inf, q[0], q[1], q[2], np.inf]
    allp = pd.concat([run_region(r, whp_cut) for r in REGIONS], ignore_index=True)
    cb = CountyBoot(tm)
    log("county-block bootstrap:", len(cb.uniq), "counties, B", B, "seed", SEED)

    # consistency with 05_pocket_facilities.py
    F = allp[allp.group.isin(list(fac.GROUPS)) & allp.on_network]
    ref = pd.read_csv(OUT / "pocket_facilities_summary.csv")
    mine = F.groupby(["group", F.whp_q.astype(str)]).agg(n=("in_pocket50", "size"), k=("in_pocket50", "sum"))
    for _, rw in ref[ref.whp_q != "all"].iterrows():
        n, k = mine.loc[(rw.group, rw.whp_q)]
        assert (n, k) == (rw.facilities_on_network, rw.in_single_egress_pocket), (rw.group, rw.whp_q, n, k)
    log("facility counts match 05_pocket_facilities.py")

    rows = []
    # ---- parks ----
    P = allp[allp.group.isin(["mobile_home_park", "rv_park_campground"])].copy()
    P.drop(columns=["usfs_WHP_mean"]).to_csv(OUT / "parks_pockets.csv", index=False)
    Pn = P[P.on_network & P.GEOID.notna()].copy()
    Pn["cc"] = cb.county_codes(Pn.region, Pn.GEOID)
    tcodes = cb.codes
    onnet = (tm.n_bldg - tm.n_bldg_far150).values.astype(float)
    tq = tm.whp_q.astype(str).values
    for g, sub in Pn.groupby("group"):
        for wq in ["all", "Q1", "Q2", "Q3", "Q4", "Q1-Q3"]:
            pm = np.ones(len(sub), bool) if wq == "all" else (
                sub.whp_q.astype(str).isin(["Q1", "Q2", "Q3"]).values if wq == "Q1-Q3" else (sub.whp_q.astype(str) == wq).values)
            tmask = np.ones(len(tm), bool) if wq == "all" else (
                np.isin(tq, ["Q1", "Q2", "Q3"]) if wq == "Q1-Q3" else tq == wq)
            s2 = sub[pm]
            for where, flag, bcol in (("pocket", "in_pocket50", "n_bldg_pocket50"), ("island", "in_island", "n_bldg_island")):
                k, n = int(s2[flag].sum()), len(s2)
                bshare = tm[bcol].values[tmask].sum() / onnet[tmask].sum()
                est, lo, hi, nb = cb.ratio(np.r_[s2.cc.values, tcodes[tmask]],
                                           np.r_[s2[flag].values.astype(float), np.zeros(tmask.sum())],
                                           np.r_[np.ones(n), np.zeros(tmask.sum())],
                                           np.r_[np.zeros(n), tm[bcol].values[tmask].astype(float)],
                                           np.r_[np.zeros(n), onnet[tmask]])
                wl, wh = fac.wilson(k, n)
                rows.append(dict(part="parks", group=g, whp_q=wq, where=where, n_on_network=n, n_inside=k,
                                 share=k / n if n else np.nan, share_wilson_lo=wl, share_wilson_hi=wh,
                                 bldg_share=bshare, ratio_vs_buildings=est, ci_lo=lo, ci_hi=hi, n_boot=nb))
        log(g, "on network", len(sub), "in pockets", int(sub.in_pocket50.sum()), "in islands", int(sub.in_island.sum()))
    # Q4 vs Q1 of the park shares themselves
    for g, sub in Pn.groupby("group"):
        for where, flag in (("pocket", "in_pocket50"), ("island", "in_island")):
            A, Bq = (sub.whp_q.astype(str) == "Q4").values, (sub.whp_q.astype(str) == "Q1").values
            x = sub[flag].values.astype(float)
            est, lo, hi, nb = cb.ratio(sub.cc.values, x * A, A.astype(float), x * Bq, Bq.astype(float))
            rows.append(dict(part="parks Q4 vs Q1", group=g, whp_q="Q4/Q1", where=where, n_on_network=len(sub),
                             n_inside=int(x.sum()), ratio_vs_buildings=np.nan, share=np.nan,
                             q4_vs_q1=est, ci_lo=lo, ci_hi=hi, n_boot=nb))
    pd.DataFrame(rows).to_csv(OUT / "parks_summary.csv", index=False)

    # ---- county-block CIs for the burden ratios ----
    R = []
    F = F[F.GEOID.notna()].copy()
    F["cc"] = cb.county_codes(F.region, F.GEOID)
    for g, sub in F.groupby("group"):
        A, Bq = (sub.whp_q.astype(str) == "Q4").values, (sub.whp_q.astype(str) == "Q1").values
        x = sub.in_pocket50.values.astype(float)
        est, lo, hi, nb = cb.ratio(sub.cc.values, x * A, A.astype(float), x * Bq, Bq.astype(float))
        R.append(dict(measure=f"{g} in pockets, share", comparison="WHP Q4 vs Q1", ratio=est, ci_lo=lo, ci_hi=hi,
                      n_boot=nb, rate_a=(x * A).sum() / A.sum(), rate_b=(x * Bq).sum() / Bq.sum()))
    pop = tm.pop_total.values.astype(float)
    masks = {"WHP Q4": tq == "Q4", "WHP Q1": tq == "Q1", "WHP Q1-Q3": np.isin(tq, ["Q1", "Q2", "Q3"]),
             "tribal": (tm.tribal == "tribal").values, "non-tribal": (tm.tribal != "tribal").values,
             "rural": (tm.ur == "Rural").values, "urban": (tm.ur != "Rural").values,
             "SVI-HT Q5": (tm.svi_ht_q.astype(str) == "Q5").values, "SVI-HT Q1": (tm.svi_ht_q.astype(str) == "Q1").values}
    rur = (tm.ur == "Rural").values
    masks.update({"rural WHP Q4": rur & masks["WHP Q4"], "rural WHP Q1-Q3": rur & masks["WHP Q1-Q3"],
                  "urban WHP Q4": ~rur & masks["WHP Q4"], "urban WHP Q1": ~rur & masks["WHP Q1"]})
    for col, lab in (("est_pop_cluster_1exit", "residents of one-exit settlements"),
                     ("est_pop_island", "routing-island residents"), ("est_pop_pocket50", "pocket residents")):
        x = tm[col].values.astype(float)
        for a, b in (("WHP Q4", "WHP Q1-Q3"), ("WHP Q4", "WHP Q1"), ("tribal", "non-tribal"), ("rural", "urban"),
                     ("SVI-HT Q5", "SVI-HT Q1")):
            A, Bm = masks[a], masks[b]
            est, lo, hi, nb = cb.ratio(tcodes, x * A, pop * A, x * Bm, pop * Bm)
            R.append(dict(measure=lab, comparison=f"{a} vs {b}", ratio=est, ci_lo=lo, ci_hi=hi, n_boot=nb,
                          rate_a=(x * A).sum() / (pop * A).sum(), rate_b=(x * Bm).sum() / (pop * Bm).sum()))
    x = tm.est_pop_pocket50.values.astype(float)
    for a, b in (("rural WHP Q4", "rural WHP Q1-Q3"), ("urban WHP Q4", "urban WHP Q1")):
        A, Bm = masks[a], masks[b]
        est, lo, hi, nb = cb.ratio(tcodes, x * A, pop * A, x * Bm, pop * Bm)
        R.append(dict(measure="pocket residents", comparison=f"{a} vs {b}", ratio=est, ci_lo=lo, ci_hi=hi, n_boot=nb,
                      rate_a=(x * A).sum() / (pop * A).sum(), rate_b=(x * Bm).sum() / (pop * Bm).sum()))
    pd.DataFrame(R).assign(B=B, seed=SEED).to_csv(OUT / "burden_ratios_cb.csv", index=False)

    # ---- Part 4: facility ratios adjusted like the residents' ratio (14_adjusted.py): Mantel-Haenszel over strata ----
    adj = importlib.import_module("14_adjusted")
    land = pd.concat([pd.read_parquet(f, columns=["GEOID", "ALAND"]) for f in
                      sorted((Path(__file__).resolve().parents[1] / "data" / "strata").glob("*/*-strata-tract-table.parquet"))])
    land = land.assign(GEOID=land.GEOID.astype(str)).drop_duplicates("GEOID")
    d = tm[["GEOID", "region", "pop_total", "ur"]].merge(land, on="GEOID", how="left")
    dens = d.pop_total / (d.ALAND.fillna(0) / 1e6).clip(lower=0.01)
    d["dens3"] = dens.groupby(d.region).transform(
        lambda s: pd.qcut(s.rank(method="first"), 3, labels=["low", "mid", "high"])).astype(str)
    Fa = F[F.whp_q.notna()].drop(columns=["cc"]).merge(d[["GEOID", "ur", "dens3"]], on="GEOID", how="inner")
    Fa["cc"] = cb.county_codes(Fa.region, Fa.GEOID)
    nC, A4 = len(cb.uniq), []
    for g, sub in Fa.groupby("group"):
        qq = sub.whp_q.astype(str).map({"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3}).values.astype(np.int64)
        for alab, cols in (("none (crude, populated tracts)", []), ("region", ["region"]),
                           ("region x rural", ["region", "ur"]), ("region x rural x density", ["region", "ur", "dens3"])):
            skey = sub[cols].astype(str).agg("|".join, axis=1) if cols else pd.Series("all", index=sub.index)
            scode, slev = pd.factorize(skey, sort=True)
            n_s = len(slev)
            cell = (sub.cc.values * n_s + scode) * 4 + qq
            Yc = np.bincount(cell, sub.in_pocket50.values.astype(float), nC * n_s * 4).reshape(nC, n_s * 4)
            Tc = np.bincount(cell, None, nC * n_s * 4).reshape(nC, n_s * 4).astype(float)
            s_of, q_of = np.repeat(np.arange(n_s), 4), np.tile(np.arange(4), n_s)
            est = adj.mh_rr(Yc.sum(0), Tc.sum(0), s_of, q_of, n_s)
            Yr, Tr = cb.W @ Yc, cb.W @ Tc
            reps = np.array([adj.mh_rr(Yr[b], Tr[b], s_of, q_of, n_s) for b in range(B)])
            reps = reps[np.isfinite(reps)]
            lo, hi = np.percentile(reps, [2.5, 97.5])
            t0 = Tc.sum(0).reshape(n_s, 4)
            A4.append(dict(group=g, adjusted_for=alab, ratio=est, ci_lo=lo, ci_hi=hi, n_boot=len(reps),
                           facilities=len(sub), strata=n_s, strata_with_q1_q4=int(((t0[:, 0] > 0) & (t0[:, 3] > 0)).sum())))
    A4 = pd.DataFrame(A4).assign(B=B, seed=SEED)
    A4.to_csv(OUT / "facility_adjusted_cb.csv", index=False)
    print(A4.round(3).to_string(index=False))

    # ---- island categories (01_islands.py tables, summarised so the counts can be checked from a small file) ----
    I = pd.concat([pd.read_parquet(OUT / f"{r}_islands.parquet", columns=["category", "n_bldg", "est_pop"])
                   .assign(region=r) for r in REGIONS])
    IC = I.groupby(["region", "category"]).agg(islands=("n_bldg", "size"), n_bldg=("n_bldg", "sum"),
                                               est_pop=("est_pop", "sum")).reset_index()
    IC.to_csv(OUT / "island_categories.csv", index=False)
    log("islands", int(IC.islands.sum()), "of which class_filter", int(IC.islands[IC.category == "class_filter"].sum()))

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 20)
    print(pd.DataFrame(rows).round(4).to_string(index=False))
    print(pd.DataFrame(R).round(4).to_string(index=False))


if __name__ == "__main__":
    main()
