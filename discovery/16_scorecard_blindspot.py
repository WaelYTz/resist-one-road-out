"""Does our leaderboard model of the coverage scorecard see single-egress pockets?

Our best public-leaderboard submission (subs/m04_whp_rural_fire.csv, public RMSE 0.0596 against 0.0896 for a
constant) is a linear model of the scorecard's coverage_gap_score on 14 tract features: region indicators,
major-road length hinges, facility-presence flags, WHP rank and a rural flag. None of them measures how roads
connect. Its prediction per tract stands in for the scorecard (the true scores are not in the challenge files).
We compare it with the share of residents in single-egress pockets (>= 50 buildings; est_pop_pocket50 / pop_total
from 03_stratify.py). Scopes: all tracts, WHP-Q4 tracts (pooled quartiles), rural tracts, and the four publicly
scored regions (eastern-wa does not count on the public leaderboard). For each scope:
  bins           mean and median predicted gap by pocket-share bin 0, 0-5%, 5-20%, >20% (bins of 09_coverage_proxy.py)
  diff           mean predicted gap, >20% bin minus 0% bin
  spearman       Spearman(pocket share, predicted gap); the p-value assumes independent tracts
  centred_*      the same two statistics after subtracting the region x WHP-quartile x rural stratum mean from both
                 the predicted gap and the pocket share (what the model adds beyond region, hazard and rurality)
  top quartile   share of pocket residents living in tracts in the top quartile of predicted gap (quartiles within
                 region, cut points fixed at the full-data values), divided by the share of all residents there
  hazard Q4      the same ratio for the within-region WHP top quartile (whp_q_region == Q4), as a reference: how well
                 the hazard map alone points to pocket residents
Per region: Spearman inside each region and inside each region's WHP-Q4 tracts.
CIs: county-block bootstrap as in 14_adjusted.py (counties resampled with replacement within region, all tracts of
a drawn county kept), B = 2000, numpy default_rng(20261017); percentile 95% intervals.

Inputs : subs/m04_whp_rural_fire.csv (GEOID as text, coverage_gap_score), discovery/out/tract_metrics_all.parquet
Output : discovery/out/blindspot.csv  (long format: scope, measure, level, n_tracts, value, ci_lo, ci_hi, p_value)
Usage  : python -I discovery/16_scorecard_blindspot.py [MODEL]
         MODEL (default m04_whp_rural_fire) is any submitted model in subs/; a non-default model writes
         discovery/out/blindspot_MODEL.csv. m11_pocket carries a pocket-share term whose weight was measured against
         the hidden scores by a leaderboard probe (p_pocket_share), so it shows how much the score itself registers
         pockets; m13_grad4 is the best public model (FINDINGS 4.12b).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "discovery" / "out"
MODEL = sys.argv[1] if len(sys.argv) > 1 else "m04_whp_rural_fire"
PRED = ROOT / "subs" / f"{MODEL}.csv"
SEED = 20261017
B = 2000
BINS = [-1e-9, 0.0, 0.05, 0.20, 10]
LABELS = ["0%", "0-5%", "5-20%", ">20%"]
SCORED = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]


def load():
    s = pd.read_csv(PRED, dtype={"GEOID": str})
    t = pd.read_parquet(OUT / "tract_metrics_all.parquet")
    d = t.merge(s, on="GEOID", how="left", validate="1:1")
    assert d.coverage_gap_score.notna().all(), "populated tract without a prediction"
    d["pocket_share"] = d.est_pop_pocket50 / d.pop_total
    d["bin"] = pd.cut(d.pocket_share, BINS, labels=False).astype(int)
    d["county"] = d.GEOID.str[:5]
    d["stratum"] = d.region + "|" + d.whp_q.astype(str) + "|" + d.ur
    d["top_gap_q"] = d.groupby("region").coverage_gap_score.transform(lambda x: pd.qcut(x, 4, labels=False)) == 3
    return d, len(s)


def scalars(A, i):
    """Scalar statistics on the tract index array i (resampled or not)."""
    g, ps, b, st, top, hz, pop, pk = (A[k][i] for k in ("g", "ps", "b", "st", "top", "hz", "pop", "pk"))
    n_st = A["n_st"]
    cnt = np.maximum(np.bincount(st, minlength=n_st), 1)
    gc = g - (np.bincount(st, g, n_st) / cnt)[st]
    pc = ps - (np.bincount(st, ps, n_st) / cnt)[st]
    hi, lo = b == 3, b == 0
    return dict(diff_gt20_vs_0=g[hi].mean() - g[lo].mean(),
                spearman=spearmanr(ps, g).statistic,
                centred_diff_gt20_vs_0=gc[hi].mean() - gc[lo].mean(),
                centred_spearman=spearmanr(pc, gc).statistic,
                top_quartile_ratio=(pk[top].sum() / pk.sum()) / (pop[top].sum() / pop.sum()),
                whp_q4_region_ratio=(pk[hz].sum() / pk.sum()) / (pop[hz].sum() / pop.sum()))


def main():
    d, n_pred = load()
    print(f"{len(d)} populated tracts, all with a prediction ({n_pred} rows in the submission)")
    st_code, _ = pd.factorize(d.stratum, sort=True)
    A = dict(g=d.coverage_gap_score.values, ps=d.pocket_share.values, b=d.bin.values, st=st_code,
             n_st=int(st_code.max()) + 1, top=d.top_gap_q.values,
             hz=(d.whp_q_region.astype(str) == "Q4").values, pop=d.pop_total.values.astype(float),
             pk=d.est_pop_pocket50.values)
    scopes = {"all tracts": np.ones(len(d), bool), "WHP Q4 tracts": (d.whp_q.astype(str) == "Q4").values,
              "rural tracts": (d.ur == "Rural").values, "4 scored regions": d.region.isin(SCORED).values}

    # county-block bootstrap: one set of resampled tract indices, shared by all scopes
    rng = np.random.default_rng(SEED)
    counties = d[["region", "county"]].drop_duplicates().sort_values(["region", "county"]).reset_index(drop=True)
    members = d.groupby("county").indices
    cmem = [members[c] for c in counties.county]
    by_region = [sub.index.values for _, sub in counties.groupby("region")]
    reps = {k: [] for k in scopes}
    for _ in range(B):
        drawn = np.concatenate([ids[rng.integers(0, len(ids), len(ids))] for ids in by_region])
        idx = np.concatenate([cmem[c] for c in drawn])
        for k, m in scopes.items():
            reps[k].append(scalars(A, idx[m[idx]]))
    print(f"county-block bootstrap: {len(counties)} counties, B={B}, seed {SEED}")

    rows = []
    for k, m in scopes.items():
        sub = d[m]
        for b, lab in enumerate(LABELS):
            g = sub.coverage_gap_score[sub.bin == b]
            rows.append(dict(scope=k, measure="mean_pred_gap", level=lab, n_tracts=len(g), value=g.mean()))
            rows.append(dict(scope=k, measure="median_pred_gap", level=lab, n_tracts=len(g), value=g.median()))
        rows.append(dict(scope=k, measure="mean_pred_gap", level="all", n_tracts=len(sub),
                         value=sub.coverage_gap_score.mean()))
        est = scalars(A, np.flatnonzero(m))
        R = pd.DataFrame(reps[k])
        pv = dict(spearman=spearmanr(sub.pocket_share, sub.coverage_gap_score).pvalue)
        for s, v in est.items():
            lo, hi = np.nanpercentile(R[s], [2.5, 97.5])
            rows.append(dict(scope=k, measure=s, level="", n_tracts=len(sub), value=v, ci_lo=lo, ci_hi=hi,
                             p_value=pv.get(s, np.nan)))
        for lab, sel in [("top_gap_quartile", sub.top_gap_q), ("whp_q4_region", sub.whp_q_region.astype(str) == "Q4")]:
            rows.append(dict(scope=k, measure=f"share_pocket_residents_in_{lab}", level="", n_tracts=len(sub),
                             value=sub.est_pop_pocket50[sel].sum() / sub.est_pop_pocket50.sum()))
            rows.append(dict(scope=k, measure=f"share_all_residents_in_{lab}", level="", n_tracts=len(sub),
                             value=sub.pop_total[sel].sum() / sub.pop_total.sum()))
    for r, sub in d.groupby("region"):
        for lab, s2 in [(r, sub), (f"{r}, WHP Q4", sub[sub.whp_q.astype(str) == "Q4"])]:
            res = spearmanr(s2.pocket_share, s2.coverage_gap_score)
            rows.append(dict(scope=lab, measure="spearman", level="", n_tracts=len(s2), value=res.statistic,
                             p_value=res.pvalue))
    S = pd.DataFrame(rows, columns=["scope", "measure", "level", "n_tracts", "value", "ci_lo", "ci_hi", "p_value"])
    S.to_csv(OUT / ("blindspot.csv" if MODEL == "m04_whp_rural_fire" else f"blindspot_{MODEL}.csv"), index=False)

    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 20)
    W = S[S.measure == "mean_pred_gap"].pivot(index="scope", columns="level", values="value")[LABELS + ["all"]]
    N = S[(S.measure == "mean_pred_gap") & (S.level != "all")].pivot(index="scope", columns="level",
                                                                      values="n_tracts")[LABELS]
    print("mean predicted gap by pocket-share bin\n", W.round(4).to_string())
    print("tracts per bin\n", N.to_string())
    print(S[~S.measure.isin(["mean_pred_gap", "median_pred_gap"])].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
