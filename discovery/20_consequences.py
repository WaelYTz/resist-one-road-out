"""Consequences of single-exit pockets for evacuation, fire dispatch and code compliance (Impact add-on to
discovery/FINDINGS.md). Reads only challenge files, discovery/out (pockets from 02_egress.py, action list from
15_full_action_list.py, tract metrics from 03_stratify.py) and the cached ACS tables in discovery/external/acs.

Three analyses, every number printed here (tag "[NUM]") so it can be copied into verify_findings.py:

A. Evacuation clearance bound through the single exit.
   households (HH)   = pocket residents x tract households / tract ACS population   (ACS B08201_001, B01001_001)
   housing units (HU)= pocket residents x tract housing units / tract pop_total     (challenge census-acs-housing)
   vehicles, low     = HH x share of households with >= 1 vehicle                    (1 car per car-owning household)
   vehicles, plan    = HH x vehicles available per household (ACS B08201: 1,2,3,4+ ; 4+ counted as 4)
   vehicles, high    = HU x vehicles per household (every housing unit occupied: sensitivity only)
   capacity per outbound lane: 1,900 veh/h (ideal saturation flow) for the optimistic bound, 950 veh/h (the
   planning value of an AB 747 evacuation capacity analysis) for the planning bound. Both figures from
   Fehr & Peers, "City of Camarillo Evacuation Capacity Analysis", memo of 31 Oct 2023, p. 5, hosted by the
   California Board of Forestry and Fire Protection:
   https://cdnverify.bof.fire.ca.gov/media/2nhjbses/rpc-2-b-i-do-not-print-camarillo_evacuation_capacity_analysis_103123_adamfk.pdf
   (read 2026-10-28).
   outbound lanes: 1 for residential / unclassified / tertiary exits (two-lane road, the other lane kept for
   inbound apparatus); secondary 2 (optimistic) or 1 (planning); primary / trunk / motorway 2 in both.
   clearance bound (h) = vehicles / (lanes x capacity): the minimum time for the last vehicle to pass the exit
   with perfect, queued flow. Mobilisation, smoke, inbound apparatus and downstream congestion only add to it.
   Counterfactual: a second independent exit of the same capacity halves the bound.
   Comparison: settlements (02_egress.py clusters, exits = edge-disjoint paths) of the same size band with
   >= 2 exits, each exit counted as one outbound lane (planning case).
B. Fire dispatch: Overture fire_department POIs (confidence >= 0.5, de-duplicated by name x 200 m cell, as
   05_pocket_facilities.py), attached to the nearest drivable segment (<= 150 m). Multi-source Dijkstra over the
   drivable graph (02_egress.py build_graph, edge length in EPSG:5070 metres; a station enters at the nearer end of
   its graph edge). Per pocket: road distance from the nearest station to the pocket's single link, straight-line
   distance from the pocket centroid. Threshold: five road miles (8.05 km), beyond which a building gets ISO Public
   Protection Classification 10 (Texas Department of Insurance, "FAQ: Public Protection Classification", last updated
   2023-08-15, https://tdi.texas.gov/fire/fmppcfaq.html, read 2026-10-28). Stations inside pockets: residents outside the pocket for whom such a station is
   the nearest by road, and their road distance to the nearest station if the pocket's single segment is blocked
   (stations inside pockets removed).
C. Fire-code screen: International Fire Code Appendix D, D107.1 (where adopted): one- or two-family developments
   with more than 30 dwelling units need two separate fire-apparatus access roads; exception 1: all units
   sprinklered. Dwelling proxies: buildings (n_bldg; includes outbuildings, an upper bound) and ACS housing units
   (HU above). Text read 2026-10-28 from the 2018 Seattle Fire Code Appendix D (reprints IFC 2018 D107):
   https://seattle.gov/documents/Departments/SDCI/Codes/SeattleFireCode/2018SFCAppendixD.pdf and the 2025
   California Fire Code D107: https://gocodebook.com/library/us/ca/ca-fire-code/appendix-d-fire-apparatus-access-roads/section-d107-one-or-two-family-residential-developments
   A screening count, not a violation finding: Appendix D applies only where adopted, mainly to new development,
   and exception 1 (sprinklers) cannot be checked from map data.

CIs: county-block bootstrap (counties resampled within region, B = 2000, numpy default_rng(20261028)).
Usage : python -I discovery/20_consequences.py           (graph stage ~5-10 min, then analysis)
        python -I discovery/20_consequences.py --reuse   (reuse the cached graph-stage outputs)
Outputs: discovery/out/consequences/*.csv
"""
from __future__ import annotations

import argparse
import gzip
import importlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DISC = ROOT / "discovery"
sys.path.insert(0, str(DISC))
from common import CACHE, con, load_tracts, log, p, region_outline, xy_to5070  # noqa: E402

DOUT = DISC / "out"
OUT = DISC / "out" / "consequences"
OUT.mkdir(parents=True, exist_ok=True)
ACS = DISC / "external" / "acs"
REGIONS = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]
CAP_OPT, CAP_PLAN = 1900.0, 950.0
SEED, B = 20261028, 2000
MI5 = 8046.72  # five road miles in metres (ISO PPC Class 10 threshold, see docstring)
BANDS = [0, 2000, 5000, MI5, 16000, np.inf]  # road-distance bands to the nearest station (m)
BAND_LAB = ["0-2", "2-5", "5-5mi", "5mi-16", ">16"]
UNPAVED = {"unpaved", "gravel", "dirt", "ground", "compacted", "fine_gravel", "sand", "grass", "mud"}


def num(label, value, fmt="{:,.0f}"):
    print(f"[NUM] {label}: {fmt.format(value)}")


# --------------------------------------------------------------------------------------------- graph stage
def graph_stage(region: str):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    import shapely
    eg = importlib.import_module("02_egress")
    t0 = time.time()
    c = con()
    tr, tg = load_tracts(region)
    region_poly, pieces = region_outline(tg)
    G = eg.build_graph(c, region, "roads", None, "d", region_poly, pieces)
    Bz = np.load(CACHE / f"{region}_bldg.npz")
    bx, by, btr, bseg = Bz["x"].astype(np.float64), Bz["y"].astype(np.float64), Bz["tract"], Bz["seg"]
    n_t = np.bincount(btr[btr >= 0], minlength=len(tr))
    per_b = np.where(n_t > 0, tr.pop_total.values / np.maximum(n_t, 1), 0.0)
    bpop = np.where(btr >= 0, per_b[np.maximum(btr, 0)], 0.0)
    batt = eg.attach_buildings(G, bx, by, bseg)
    pu = np.where(batt >= 0, G["pocket"][G["eu"][np.maximum(batt, 0)]], -1)
    pv = np.where(batt >= 0, G["pocket"][G["ev"][np.maximum(batt, 0)]], -1)
    bpocket = np.where(pu >= 0, pu, pv)
    psize = np.bincount(bpocket[bpocket >= 0], minlength=int(G["pocket"].max()) + 1)

    P = pd.read_parquet(DOUT / f"{region}_pockets.parquet",
                        columns=["pocket", "n_bldg", "exit_outside_region", "cx", "cy"])
    match = psize[P.pocket.values] == P.n_bldg.values
    log(region, f"pockets in parquet {len(P)}, building count reproduced for {match.sum()}")
    # single link of each pocket: edge with one end in the core, the other in the pocket (first one, as in 02)
    u, v = G["u"], G["v"]
    pc = np.where(G["pocket"][u] >= 0, G["pocket"][u], G["pocket"][v])
    att = (G["core"][u] ^ G["core"][v]) & (pc >= 0) & ~G["virtual"]
    ae = pd.Series(np.where(att)[0]).groupby(pc[att]).first()
    e = ae.reindex(P.pocket.values).values
    has_e = ~np.isnan(e)
    ei = np.nan_to_num(e, nan=0).astype(np.int64)
    gate = np.where(G["core"][u[ei]], v[ei], u[ei])   # pocket-side end of the single link
    exitn = np.where(G["core"][u[ei]], u[ei], v[ei])  # core-side end
    seg = G["eseg"][ei]
    # surface of the single link (Overture road_surface rules; any unpaved value along the segment)
    sur = c.execute(f"SELECT s.si, list_transform(r.road_surface, x -> x.value) AS vals FROM d_s s JOIN "
                    f"'{p(region, 'roads')}' r USING(id) WHERE s.si IN ({','.join(map(str, np.unique(seg)))})"
                    ).fetchdf()
    def _vals(x):
        try:
            return [str(s) for s in x if isinstance(s, str)]
        except TypeError:  # NA / None: no surface rule
            return []
    sur["vals"] = sur.vals.apply(_vals)
    sur["unpaved"] = sur.vals.apply(lambda l: any(x in UNPAVED for x in l))
    sur["surface"] = sur.vals.apply(lambda l: "|".join(sorted(set(l))))
    sur = sur.set_index("si")

    # fire stations
    poi = c.execute(f"""SELECT id, names.primary AS name, ST_X(geometry) x, ST_Y(geometry) y
                        FROM '{p(region, 'pois')}' WHERE categories.primary = 'fire_department'
                        AND confidence >= 0.5 ORDER BY id""").fetchdf()
    px, py = xy_to5070(poi.x.values, poi.y.values)
    px, py = np.asarray(px), np.asarray(py)
    key = poi.name.fillna("").str.lower().str.strip()
    keep = ~pd.DataFrame({"k": key, "gx": np.floor(px / 200), "gy": np.floor(py / 200)}).duplicated().values
    poi, px, py = poi[keep].reset_index(drop=True), px[keep], py[keep]
    tree = shapely.STRtree(G["geoms"])
    (qq, tt), _ = tree.query_nearest(shapely.points(px, py), max_distance=150.0, return_distance=True,
                                     all_matches=False)
    pseg = np.full(len(poi), -1, np.int64)
    pseg[qq] = tt
    patt = eg.attach_buildings(G, px, py, pseg)
    on = patt >= 0
    a_ = np.maximum(patt, 0)
    du = np.hypot(G["nx"][G["eu"][a_]] - px, G["ny"][G["eu"][a_]] - py)
    dv = np.hypot(G["nx"][G["ev"][a_]] - px, G["ny"][G["ev"][a_]] - py)
    snode = np.where(du <= dv, G["eu"][a_], G["ev"][a_])
    qu = np.where(on, G["pocket"][G["eu"][a_]], -1)
    qv = np.where(on, G["pocket"][G["ev"][a_]], -1)
    spocket = np.where(qu >= 0, qu, qv)
    valid50 = set(P.loc[(P.n_bldg >= 50) & ~P.exit_outside_region, "pocket"].tolist())
    s_in50 = np.array([k in valid50 for k in spocket])
    poi["region"], poi["on_network"], poi["pocket"], poi["in_pocket50"] = region, on, spocket, s_in50
    poi["node"] = np.where(on, snode, -1)

    # drivable graph for Dijkstra: real edges, shortest of parallel edges, min length 1 cm
    eu, ev, el = G["eu"], G["ev"], np.maximum(G["elen"], 0.01)
    k = eu != ev
    a, b, w = np.minimum(eu[k], ev[k]), np.maximum(eu[k], ev[k]), el[k]
    o = np.lexsort((w, b, a))
    a, b, w = a[o], b[o], w[o]
    first = np.r_[True, (a[1:] != a[:-1]) | (b[1:] != b[:-1])]
    a, b, w = a[first], b[first], w[first]
    N = G["N"] - 1  # without the virtual OUT node
    M = coo_matrix((np.r_[w, w], (np.r_[a, b], np.r_[b, a])), shape=(N, N)).tocsr()
    src_all = np.unique(poi.node[on].values)
    src_core = np.unique(poi.node[on & ~s_in50].values)
    d_all, _, s_all = dijkstra(M, directed=True, indices=src_all, min_only=True, return_predecessors=True)
    d_core = dijkstra(M, directed=True, indices=src_core, min_only=True)

    # per pocket
    from scipy.spatial import cKDTree
    kd = cKDTree(np.column_stack([px, py]))
    dl, _ = kd.query(np.column_stack([P.cx.values, P.cy.values]), k=1)
    n_in = pd.Series(1, index=spocket[on & s_in50]).groupby(level=0).sum()
    R = pd.DataFrame({
        "region": region, "pocket": P.pocket.values, "bldg_count_reproduced": match, "has_link": has_e,
        "link_len_m": np.where(has_e, G["elen"][np.minimum(ei, len(G["elen"]) - 1)], np.nan),
        "d_road_gate_km": np.where(has_e, d_all[gate] / 1000, np.nan),
        "d_road_gate_outside_km": np.where(has_e, d_core[gate] / 1000, np.nan),
        "d_road_exit_km": np.where(has_e, d_all[exitn] / 1000, np.nan),
        "d_line_centroid_km": dl / 1000,
        "stations_inside": n_in.reindex(P.pocket.values).fillna(0).astype(int).values,
        "link_unpaved": np.where(has_e, sur.unpaved.reindex(seg).fillna(False).values, False),
        "link_surface": np.where(has_e, sur.surface.reindex(seg).fillna("").values, ""),
    })
    # per building: road distance to the nearest station (nearer end of its edge), nearest station's node
    okb = batt >= 0
    ba = np.maximum(batt, 0)
    nu, nv = G["eu"][ba], G["ev"][ba]
    use_u = d_all[nu] <= d_all[nv]
    bnode = np.where(use_u, nu, nv)
    bd = np.where(okb, d_all[bnode], np.nan)
    bdc = np.where(okb, d_core[bnode], np.nan)
    bsrc = np.where(okb, s_all[bnode], -9999)
    pk_ok = P.loc[(P.n_bldg >= 50) & ~P.exit_outside_region, "pocket"].values
    in50 = np.isin(bpocket, pk_ok)
    # tract x band sums of residents (pocket >= 50 verifiable vs other), for the dispatch comparison
    band = np.digitize(np.where(np.isfinite(bd), bd, 1e12), BANDS[1:-1])
    band = np.where(okb, band, -1)
    rows = []
    for grp, m in (("pocket", in50), ("other", ~in50)):
        for bi in range(-1, len(BAND_LAB)):
            mm = m & (band == bi) & (btr >= 0)
            s = np.bincount(btr[mm], bpop[mm], minlength=len(tr))
            rows.append(pd.DataFrame({"GEOID": tr.GEOID.values, "group": grp,
                                      "band": "unattached" if bi < 0 else BAND_LAB[bi], "pop": s}))
    TB = pd.concat(rows)
    TB = TB[TB["pop"] > 0]
    TB["region"] = region
    # stations inside pockets: residents outside that pocket whose nearest station (by road) is one of them
    st_in_nodes = poi.loc[on & s_in50, ["node", "pocket"]].drop_duplicates("node")
    node2pk = dict(zip(st_in_nodes.node, st_in_nodes.pocket))
    src_pk = pd.Series(bsrc).map(node2pk)
    aff = okb & src_pk.notna().values & (bpocket != src_pk.fillna(-2).values) & ~in50
    A = pd.DataFrame({"region": region, "station_node": bsrc[aff], "station_pocket": src_pk.values[aff],
                      "pop": bpop[aff], "d_before_km": bd[aff] / 1000, "d_after_km": bdc[aff] / 1000,
                      "GEOID": tr.GEOID.values[np.maximum(btr[aff], 0)]})
    stations = poi.drop(columns=["x", "y"]).assign(x5070=px, y5070=py)
    log(region, f"stations {len(poi)} on network {on.sum()} inside pockets>=50 {s_in50.sum()}; "
        f"affected outside residents {A['pop'].sum():.0f}; {time.time() - t0:.0f}s")
    return R, TB, A, stations


# --------------------------------------------------------------------------------------------- ACS
def load_acs():
    cols = ["B08201001", "B08201002", "B08201003", "B08201004", "B08201005", "B08201006", "B01001001"]
    rows = []
    files = sorted(ACS.glob("acs2024_5yr_b*.json.gz"))
    for f in files:
        js = json.loads(gzip.decompress(f.read_bytes()))
        assert js["release"]["id"] == "acs2024_5yr"
        for gid, tabs in js["data"].items():
            rec = {"GEOID": gid.removeprefix("14000US")}
            for col in cols:
                rec[col] = tabs.get(col[:6], {}).get("estimate", {}).get(col)
            rows.append(rec)
    a = pd.DataFrame(rows).drop_duplicates("GEOID")
    for col in cols:
        a[col] = pd.to_numeric(a[col], errors="coerce")
    hh = a.B08201001
    a["hh_per_person"] = np.where(a.B01001001 > 0, hh / a.B01001001, np.nan)
    a["car_share"] = np.where(hh > 0, 1 - a.B08201002 / hh, np.nan)
    a["veh_per_hh"] = np.where(hh > 0, (a.B08201003 + 2 * a.B08201004 + 3 * a.B08201005 + 4 * a.B08201006) / hh,
                               np.nan)
    print(f"ACS cache: {len(files)} files, {len(a)} tracts (acs2024_5yr, B08201 + B01001)")
    return a[["GEOID", "hh_per_person", "car_share", "veh_per_hh"]]


def county_boot(df, num_col, den_col, by, levels, rng):
    """County-block bootstrap of sum(num)/sum(den) per level of `by`; returns {level: (point, lo, hi)}."""
    d = df.copy()
    d["county"] = d.GEOID.str[:5]
    agg = d.groupby(["region", "county", by], observed=True)[[num_col, den_col]].sum().reset_index()
    cl = agg[["region", "county"]].drop_duplicates().sort_values(["region", "county"]).reset_index(drop=True)
    cl["ci"] = np.arange(len(cl))
    agg = agg.merge(cl, on=["region", "county"])
    W = np.zeros((B, len(cl)))
    for _, sub in cl.groupby("region"):
        ids = sub.ci.values
        dr = rng.integers(0, len(ids), size=(B, len(ids)))
        for bb in range(B):
            W[bb, ids] = np.bincount(dr[bb], minlength=len(ids))
    out = {}
    for lev in levels:
        s = agg[agg[by] == lev]
        nn = np.bincount(s.ci, s[num_col], len(cl))
        dd = np.bincount(s.ci, s[den_col], len(cl))
        out[lev] = (nn.sum() / dd.sum(), W @ nn / (W @ dd))
    return out


def pct(x):
    return np.nanpercentile(x, [2.5, 97.5])


# --------------------------------------------------------------------------------------------- analysis
def analysis():
    pd.set_option("display.width", 250)
    rng = np.random.default_rng(SEED)
    tm = pd.read_parquet(DOUT / "tract_metrics_all.parquet",
                         columns=["GEOID", "region", "pop_total", "whp_q", "ur", "usfs_WHP_mean"])
    tm["whp_q"] = tm.whp_q.astype(str)
    hu = pd.concat([pd.read_parquet(ROOT / "data" / "reference" / r / f"{r}-census-acs-housing.parquet",
                                    columns=["GEOID", "housing_units"]) for r in REGIONS])
    hu["GEOID"] = hu.GEOID.astype(str)
    acs = load_acs()
    T = tm.merge(hu.drop_duplicates("GEOID"), on="GEOID", how="left").merge(acs, on="GEOID", how="left")
    T["hu_per_person"] = np.where(T.pop_total > 0, T.housing_units / T.pop_total, np.nan)
    print(f"tracts {len(T)}; with housing units {T.housing_units.notna().sum()}; with ACS vehicles "
          f"{T.veh_per_hh.notna().sum()}")

    P = pd.concat([pd.read_parquet(DOUT / f"{r}_pockets.parquet") for r in REGIONS], ignore_index=True)
    P10 = P[~P.exit_outside_region].copy()
    D = pd.concat([pd.read_csv(OUT / f"{r}_dispatch_pockets.csv") for r in REGIONS], ignore_index=True)
    P10 = P10.merge(D, on=["region", "pocket"], how="left", validate="1:1")
    P10 = P10.merge(T[["GEOID", "whp_q", "ur", "hh_per_person", "car_share", "veh_per_hh", "hu_per_person"]],
                    on="GEOID", how="left")
    eg15 = importlib.import_module("15_full_action_list")
    P10["county"] = P10.GEOID.str[:5].map(eg15.COUNTY)
    # tract ratios missing (few tracts): fall back to the region median
    for col in ["hh_per_person", "car_share", "veh_per_hh", "hu_per_person"]:
        P10[col] = P10[col].fillna(P10.groupby("region")[col].transform("median"))
    P10["hh"] = P10.est_pop * P10.hh_per_person
    P10["hu"] = P10.est_pop * P10.hu_per_person
    P10["veh_low"] = P10.hh * P10.car_share
    P10["veh_plan"] = P10.hh * P10.veh_per_hh
    P10["veh_high"] = P10.hu * P10.veh_per_hh
    cls = P10.egress_class.fillna("residential")
    lanes_opt = np.where(cls.isin(["motorway", "trunk", "primary", "secondary"]), 2, 1)
    lanes_plan = np.where(cls.isin(["motorway", "trunk", "primary"]), 2, 1)
    P10["t_opt_h"] = P10.veh_low / (lanes_opt * CAP_OPT)
    P10["t_plan_h"] = P10.veh_plan / (lanes_plan * CAP_PLAN)
    P10["t_high_h"] = P10.veh_high / (lanes_plan * CAP_PLAN)
    # mid case: 1.7 vehicles per household, the demand of the cited memo (1,081-2,675 trips from 621-1,507 households)
    P10["t_mid_h"] = P10.hh * np.minimum(P10.veh_per_hh, 1.7) / (lanes_plan * CAP_PLAN)
    P = P10[P10.n_bldg >= 50].copy()   # the finding's universe: 13,775 verifiable pockets >= 50 buildings
    al = pd.read_csv(DOUT / "action_list_full.csv", dtype={"GEOID": str, "county_fips": str})
    A = P.merge(al[["region", "pocket", "n_facilities", "n_emergency", "n_schools_childcare", "n_care_homes",
                    "facilities_inside"]], on=["region", "pocket"], how="inner")
    assert len(A) == len(al) == 5095, (len(A), len(al))
    print(f"\nbuilding counts reproduced in the graph stage: {P.bldg_count_reproduced.mean():.4f} of pockets")

    # ---------------- A. clearance ----------------
    print("\n=== A. Evacuation clearance bound through the single exit ===")
    num("pockets (>= 50 buildings, verifiable)", len(P))
    num("residents in them", P.est_pop.sum())
    num("households (ACS-based estimate)", P.hh.sum())
    num("vehicles, low (1 per car-owning household)", P.veh_low.sum())
    num("vehicles, planning (all ACS vehicles)", P.veh_plan.sum())
    num("vehicles per household, pockets (planning)", P.veh_plan.sum() / P.hh.sum(), "{:.2f}")
    rows = []
    for scope, S in (("all pockets", P), ("WHP Q4 pockets", P[P.whp_q == "Q4"]), ("action list", A)):
        for case, col in (("optimistic", "t_opt_h"), ("mid (<= 1.7 veh/household)", "t_mid_h"),
                          ("planning", "t_plan_h"), ("all homes occupied", "t_high_h")):
            for th in (0.5, 1.0, 2.0):
                m = S[col] > th
                rows.append(dict(scope=scope, case=case, threshold_h=th, pockets=int(m.sum()),
                                 residents=S.est_pop[m].sum(), share_of_scope_residents=S.est_pop[m].sum() /
                                 S.est_pop.sum()))
            # second exit counterfactual (planning only)
        m = S.t_plan_h / 2 > 1.0
        rows.append(dict(scope=scope, case="planning, with a second equal exit", threshold_h=1.0,
                         pockets=int(m.sum()), residents=S.est_pop[m].sum(),
                         share_of_scope_residents=S.est_pop[m].sum() / S.est_pop.sum()))
    CT = pd.DataFrame(rows)
    CT.to_csv(OUT / "clearance_thresholds.csv", index=False)
    print(CT.round(4).to_string(index=False))
    for scope in ("all pockets", "WHP Q4 pockets", "action list"):
        for case in ("optimistic", "mid (<= 1.7 veh/household)", "planning"):
            for th in (0.5, 1.0, 2.0):
                r = CT[(CT.scope == scope) & (CT.case == case) & (CT.threshold_h == th)].iloc[0]
                num(f"{scope}: residents behind an exit needing > {th:g} h ({case})", r.residents)
                num(f"{scope}: pockets needing > {th:g} h ({case})", r.pockets)
    r = CT[(CT.scope == "all pockets") & (CT.case == "planning, with a second equal exit")].iloc[0]
    num("all pockets: residents > 1 h (planning) if a second equal exit existed", r.residents)
    r = CT[(CT.scope == "action list") & (CT.case == "planning, with a second equal exit")].iloc[0]
    num("action list: residents > 1 h (planning) if a second equal exit existed", r.residents)

    def wq(x, w, q):
        o = np.argsort(x.values)
        cw = np.cumsum(w.values[o]) / w.sum()
        return x.values[o][np.searchsorted(cw, q)]
    for scope, S in (("all pockets", P), ("action list", A)):
        for case, col in (("optimistic", "t_opt_h"), ("mid", "t_mid_h"), ("planning", "t_plan_h")):
            num(f"{scope}: resident-weighted median clearance, {case} (min)", 60 * wq(S[col], S.est_pop, 0.5),
                "{:.1f}")
            num(f"{scope}: resident-weighted 90th pct clearance, {case} (min)", 60 * wq(S[col], S.est_pop, 0.9),
                "{:.1f}")

    # hazard gradient of "behind an exit needing > 1 h (planning)": share of all residents, Q4 vs Q1
    pt = P.assign(gt1=np.where(P.t_plan_h > 1, P.est_pop, 0.0)).groupby("GEOID").gt1.sum()
    TT = T[["GEOID", "region", "pop_total", "whp_q"]].copy()
    TT["gt1"] = TT.GEOID.map(pt).fillna(0.0)
    bt = county_boot(TT, "gt1", "pop_total", "whp_q", ["Q1", "Q2", "Q3", "Q4"], rng)
    for q in ("Q1", "Q4"):
        lo, hi = pct(bt[q][1])
        num(f"share of all {q} residents behind an exit needing > 1 h (planning), %", 100 * bt[q][0], "{:.2f}")
        num(f"  CI low {q} %", 100 * lo, "{:.2f}")
        num(f"  CI high {q} %", 100 * hi, "{:.2f}")
    ratio = bt["Q4"][1] / bt["Q1"][1]
    lo, hi = pct(ratio)
    num("Q4 / Q1 ratio of residents behind an exit needing > 1 h (planning)", bt["Q4"][0] / bt["Q1"][0], "{:.2f}")
    num("  CI low", lo, "{:.2f}")
    num("  CI high", hi, "{:.2f}")

    # comparison with multi-exit settlements of the same size band (planning case)
    C = pd.concat([pd.read_parquet(DOUT / f"{r}_clusters.parquet",
                                   columns=["n_bldg", "est_pop", "exits", "exits_valid", "GEOID", "region",
                                            "locality"]) for r in REGIONS], ignore_index=True)
    C = C.merge(T[["GEOID", "hh_per_person", "veh_per_hh", "whp_q"]], on="GEOID", how="left")
    C["veh_plan"] = C.est_pop * C.hh_per_person.fillna(T.hh_per_person.median()) * \
        C.veh_per_hh.fillna(T.veh_per_hh.median())
    band = (C.est_pop >= 1000) & (C.est_pop < 5000)
    M2 = C[band & C.exits_valid & (C.exits >= 2)].copy()
    M2["t_plan_h"] = M2.veh_plan / (M2.exits * CAP_PLAN)
    Pb = P[(P.est_pop >= 1000) & (P.est_pop < 5000)]
    num("pockets of 1,000-4,999 residents", len(Pb))
    num("  their residents", Pb.est_pop.sum())
    num("  share of their residents behind > 1 h (planning), %", 100 * Pb.est_pop[Pb.t_plan_h > 1].sum() /
        Pb.est_pop.sum(), "{:.1f}")
    num("  resident-weighted median clearance (planning, min)", 60 * wq(Pb.t_plan_h, Pb.est_pop, 0.5), "{:.0f}")
    num("multi-exit settlements (>= 2 exits) of 1,000-4,999 residents", len(M2))
    num("  their median number of exits", M2.exits.median(), "{:.0f}")
    num("  share of their residents behind > 1 h (planning, 1 lane per exit), %",
        100 * M2.est_pop[M2.t_plan_h > 1].sum() / M2.est_pop.sum(), "{:.1f}")
    num("  resident-weighted median clearance (planning, min)", 60 * wq(M2.t_plan_h, M2.est_pop, 0.5), "{:.0f}")

    # top 10 high-hazard pockets (action list) by planning clearance bound
    A["clear_min_opt"] = 60 * A.t_opt_h
    A["clear_min_plan"] = 60 * A.t_plan_h
    A["clear_min_high"] = 60 * A.t_high_h
    A["clear_min_mid"] = 60 * A.t_mid_h
    A = A.merge(al[["region", "pocket", "osm_class"]], on=["region", "pocket"], how="left")
    ac = ["county", "county_fips", "locality", "GEOID", "lat", "lon", "n_bldg", "est_pop", "hh", "hu", "egress_road",
          "egress_class", "link_unpaved", "clear_min_opt", "clear_min_mid", "clear_min_plan", "clear_min_high",
          "d_road_gate_km", "d_line_centroid_km", "stations_inside", "n_care_homes", "n_schools_childcare",
          "n_emergency", "osm_class"]
    A.assign(county_fips=A.GEOID.str[:5]).sort_values("clear_min_plan", ascending=False)[ac].round(
        {c: 2 for c in ac if c.startswith(("clear_", "d_", "hh", "hu", "est_"))}).to_csv(
        OUT / "action_list_clearance.csv", index=False)
    top = A.sort_values("t_plan_h", ascending=False).head(10)
    cols = ["county", "locality", "GEOID", "lat", "lon", "n_bldg", "est_pop", "hh", "hu", "veh_low", "veh_plan",
            "egress_road", "egress_class", "link_unpaved", "clear_min_opt", "clear_min_mid", "clear_min_plan",
            "clear_min_high", "d_road_gate_km", "stations_inside", "facilities_inside", "osm_class", "usfs_WHP_mean"]
    top[cols].to_csv(OUT / "top10_clearance.csv", index=False)
    print("\nTop 10 WHP-Q4 single-exit pockets by clearance bound (planning):")
    for i, r in enumerate(top.itertuples(), 1):
        print(f"[NUM] top{i}: {r.locality} | {r.county} | tract {r.GEOID} | residents {r.est_pop:,.0f} | "
              f"households {r.hh:,.0f} | exit {r.egress_road} ({r.egress_class}) | clearance "
              f"{r.clear_min_opt:.0f}-{r.clear_min_plan:.0f} min (mid {r.clear_min_mid:.0f}; all homes occupied "
              f"{r.clear_min_high:.0f}) | OSM class {r.osm_class} | "
              f"nearest station by road {r.d_road_gate_km:.1f} km | inside: {r.facilities_inside}")

    # ---------------- B. dispatch ----------------
    print("\n=== B. Fire dispatch ===")
    for scope, S in (("all pockets", P), ("action list", A)):
        num(f"{scope}: residents cut off if the single segment is blocked", S.est_pop.sum())
    cq = P.groupby("whp_q").agg(pockets=("pocket", "size"), residents=("est_pop", "sum"))
    cq["share_of_quartile_residents"] = cq.residents / T.groupby("whp_q").pop_total.sum()
    print(cq.round(4).to_string())
    for q, r in cq.iterrows():
        num(f"cut off if blocked, WHP {q}: residents", r.residents)
    cc = A.groupby("county").agg(pockets=("pocket", "size"), residents=("est_pop", "sum"),
                                 gt1h_plan=("t_plan_h", lambda s: int((s > 1).sum())),
                                 residents_gt1h_plan=("est_pop", lambda s: s[A.loc[s.index, "t_plan_h"] > 1].sum()),
                                 median_road_km_to_station=("d_road_gate_km", "median"))
    cc = cc.sort_values("residents", ascending=False)
    cc.to_csv(OUT / "county_cutoff_action_list.csv")
    print(cc.head(10).round(1).to_string())
    dd = P[np.isfinite(P.d_road_gate_km)]
    for scope, S in (("all pockets", dd), ("action list", dd.merge(al[["region", "pocket"]]))):
        num(f"{scope}: resident-weighted median road km, nearest fire station to the single link",
            wq(S.d_road_gate_km, S.est_pop, 0.5), "{:.1f}")
        m = S.d_road_gate_km > MI5 / 1000
        num(f"{scope}: residents whose single link is > 5 road miles from any fire station", S.est_pop[m].sum())
        num(f"{scope}: pockets whose single link is > 5 road miles from any fire station", m.sum())
    num("pockets with no road path to any station (unreached)", (~np.isfinite(P.d_road_gate_km)).sum())
    # residents' road distance to the nearest station: pocket vs other residents, by WHP quartile
    TB = pd.concat([pd.read_csv(OUT / f"{r}_dispatch_bands.csv", dtype={"GEOID": str}) for r in REGIONS])
    TB = TB.merge(T[["GEOID", "whp_q"]], on="GEOID", how="left")
    TB["gt8"] = np.where(TB.band.isin(["5mi-16", ">16"]), TB["pop"], 0.0)
    TB = TB[TB.band != "unattached"]
    tb = TB.groupby(["GEOID", "region", "whp_q", "group"])[["gt8", "pop"]].sum().unstack("group").fillna(0)
    tb.columns = [f"{a}_{b}" for a, b in tb.columns]
    tb = tb.reset_index()
    for q in ("Q4", "all"):
        s = tb if q == "all" else tb[tb.whp_q == q]
        rp, ro = s.gt8_pocket.sum() / s.pop_pocket.sum(), s.gt8_other.sum() / s.pop_other.sum()
        num(f"WHP {q}: pocket residents > 5 road miles from a station, %", 100 * rp, "{:.1f}")
        num(f"WHP {q}: other residents > 5 road miles from a station, %", 100 * ro, "{:.1f}")
    # stations inside pockets
    S_ = pd.concat([pd.read_csv(OUT / f"{r}_stations.csv") for r in REGIONS], ignore_index=True)
    Af = pd.concat([pd.read_csv(OUT / f"{r}_dispatch_affected.csv", dtype={"GEOID": str}) for r in REGIONS],
                   ignore_index=True)
    num("fire_department POIs (conf >= 0.5, de-duplicated)", len(S_))
    num("  on the drivable network (<= 150 m)", S_.on_network.sum())
    num("  inside a single-exit pocket (>= 50 bldg)", S_.in_pocket50.sum())
    sq = S_[S_.in_pocket50].merge(P[["region", "pocket", "whp_q"]], on=["region", "pocket"], how="left")
    num("  of which in WHP Q4 pockets", (sq.whp_q == "Q4").sum())
    num("residents outside pockets whose nearest station (road) is inside a pocket", Af["pop"].sum())
    num("  stations inside pockets that are the nearest station for someone outside", Af.groupby(
        ["region", "station_node"]).ngroups)
    fin = Af[np.isfinite(Af.d_after_km)]
    num("  their resident-weighted median road km to the nearest station, now",
        wq(fin.d_before_km, fin["pop"], 0.5), "{:.1f}")
    num("  same, nearest station NOT itself behind a single segment", wq(fin.d_after_km, fin["pop"], 0.5), "{:.1f}")
    inc = fin.d_after_km - fin.d_before_km
    num("  resident-weighted median added road km", wq(inc, fin["pop"], 0.5), "{:.1f}")
    num("  residents whose nearest station would move > 5 km further", fin["pop"][inc > 5].sum())
    Af = Af.merge(T[["GEOID", "whp_q"]], on="GEOID", how="left")
    num("  of the affected residents, in WHP Q4 tracts", Af["pop"][Af.whp_q == "Q4"].sum())
    # straight-line check
    num("all pockets: resident-weighted median straight-line km, centroid to nearest station",
        wq(P.d_line_centroid_km, P.est_pop, 0.5), "{:.1f}")
    num("action list: single link flagged unpaved in Overture (pockets)", A.link_unpaved.sum())

    # ---------------- C. facilities with special evacuation needs ----------------
    print("\n=== C. Schools, care homes and stations behind a slow single exit (action list) ===")
    for g in ("n_care_homes", "n_schools_childcare", "n_emergency"):
        num(f"action list: {g} (facilities)", A[g].sum())
        num(f"action list: {g} behind an exit needing > 30 min (planning)", A.loc[A.t_plan_h > 0.5, g].sum())
        num(f"action list: {g} behind an exit needing > 1 h (planning)", A.loc[A.t_plan_h > 1, g].sum())

    # ---------------- D. IFC D107.1 screen ----------------
    print("\n=== D. IFC Appendix D, D107.1 screen (> 30 dwelling units, one access road) ===")
    rows = []
    for scope, S in (("all pockets", P), ("WHP Q4 pockets", P[P.whp_q == "Q4"]), ("action list", A)):
        for proxy, col in (("buildings", "n_bldg"), ("ACS housing units", "hu"), ("ACS households", "hh")):
            m = S[col] > 30
            rows.append(dict(scope=scope, proxy=proxy, pockets=int(m.sum()), residents=S.est_pop[m].sum(),
                             dwellings=S[col][m].sum()))
            num(f"IFC screen, {scope}, proxy {proxy}: pockets > 30", m.sum())
            num(f"IFC screen, {scope}, proxy {proxy}: residents in them", S.est_pop[m].sum())
            num(f"IFC screen, {scope}, proxy {proxy}: dwellings in them", S[col][m].sum())
    small = P10[(P10.n_bldg > 30) & (P10.n_bldg < 50)]
    num("IFC screen, extra pockets of 31-49 buildings (not in the finding's universe)", len(small))
    num("  their residents", small.est_pop.sum())
    pd.DataFrame(rows).to_csv(OUT / "ifc_d107_screen.csv", index=False)
    ifc = A[A.hu > 30].sort_values("hu", ascending=False).head(10)
    ifc[["county", "locality", "GEOID", "n_bldg", "hu", "hh", "est_pop", "egress_road", "egress_class",
         "clear_min_opt", "clear_min_plan", "facilities_inside"]].to_csv(OUT / "ifc_d107_top10.csv", index=False)
    print("10 largest WHP-Q4 single-exit pockets by ACS housing units (all > 30):")
    for i, r in enumerate(ifc.itertuples(), 1):
        print(f"[NUM] ifc{i}: {r.locality} | {r.county} | ~{r.hu:,.0f} housing units ({r.n_bldg:,} buildings) | "
              f"residents {r.est_pop:,.0f} | exit {r.egress_road}")

    keep = ["region", "pocket", "GEOID", "county", "locality", "lat", "lon", "whp_q", "n_bldg", "est_pop", "hh",
            "hu", "veh_low", "veh_plan", "veh_high", "egress_road", "egress_class", "link_unpaved", "link_surface",
            "t_opt_h", "t_plan_h", "t_high_h", "d_road_gate_km", "d_road_gate_outside_km", "d_line_centroid_km",
            "stations_inside", "bldg_count_reproduced"]
    P[keep].assign(on_action_list=P.set_index(["region", "pocket"]).index.isin(
        A.set_index(["region", "pocket"]).index)).to_csv(OUT / "pocket_consequences.csv", index=False)
    print(f"\nwrote {OUT}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reuse", action="store_true", help="reuse cached graph-stage outputs in out/")
    ap.add_argument("--regions", nargs="*", default=REGIONS)
    args = ap.parse_args()
    for r in args.regions:
        if args.reuse and (OUT / f"{r}_dispatch_pockets.csv").exists():
            continue
        R, TB, A, S = graph_stage(r)
        R.to_csv(OUT / f"{r}_dispatch_pockets.csv", index=False)
        TB.to_csv(OUT / f"{r}_dispatch_bands.csv", index=False)
        A.to_csv(OUT / f"{r}_dispatch_affected.csv", index=False)
        S.to_csv(OUT / f"{r}_stations.csv", index=False)
    if set(args.regions) == set(REGIONS):
        analysis()


if __name__ == "__main__":
    main()
