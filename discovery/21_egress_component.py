"""What a fourth scorecard component, egress_gap, would change: a worked ranking consequence.

The challenge composite is "the mean of the defined components only" (data/README.md: transport_gap, building_gap,
poi_gap). We propose a fourth component
    egress_gap = share of the tract's residents who live in a single-egress pocket of >= 50 buildings
               = est_pop_pocket50 / pop_total            (discovery/out/tract_metrics_all.parquet, from 03_stratify.py)
and add it to the composite. The hidden reference scores are not in the challenge files, so a leaderboard model's
prediction S stands in for today's coverage_gap_score (default m14_grad, our best public model; m04 and m11 can be
passed for comparison). With k defined components today, an equal-weight mean of the defined components becomes
    S_new = (k * S + egress_gap) / (k + 1) = (1 - w) * S + w * egress_gap,   w = 1 / (k + 1).
k is not in the challenge files, so we report fixed weights: w = 1/4 (all three components defined, the most common
case and the smallest equal weight), w = 0.2 (a down-weighted sensitivity) and w = 1/3 (two components defined, e.g.
no named highway in the tract).

For each weight the script reports, pooled over the five regions and within each region:
  worst decile      the ceil(10%) tracts with the highest score (pooled: 977 of 9,767; ties broken by GEOID)
  changed           tracts in the new worst decile that were not in today's (the same number leave it)
  pocket share      share of all pocket residents, and of all residents, who live in worst-decile tracts
  group counts      rural (ur_class), tribal (tribal_any), WHP Q4 (pooled quartiles), SVI Q5 tracts in the worst decile
  movers            profile of the tracts that enter and the tracts that leave (WHP, rural, tribal, SVI, pocket share)
  rank shift        mean change of the pooled percentile rank (0 = best, 100 = worst) by group
and, within WHP Q4, the contrast the organisers can test on the hidden scores: mean score of tracts with > 20% of
residents in pockets minus tracts with none (today's stand-in, and with the component added).
It also runs the 5-line organiser query below on the stand-in, to show it executes and what it returns.

Inputs : subs/<MODEL>.csv (GEOID as text, coverage_gap_score), discovery/out/tract_metrics_all.parquet
Output : discovery/out/egress_component.csv            (long format: model, weight, scope, measure, value)
         discovery/out/egress_component_movers.csv     (one row per tract entering or leaving the pooled worst decile)
Usage  : python -I discovery/21_egress_component.py [MODEL]     (default m14_grad; a few seconds)
         a non-default MODEL writes egress_component_<MODEL>.csv and egress_component_movers_<MODEL>.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "discovery" / "out"
MODEL = sys.argv[1] if len(sys.argv) > 1 else "m14_grad"
WEIGHTS = {"0.2": 0.2, "1/4": 0.25, "1/3": 1 / 3}
SUFFIX = "" if MODEL == "m14_grad" else f"_{MODEL}"
# Five lines for the organisers (FINDINGS 4.12b): run from the repository root with the reference
# <region>-coverage-gap.csv files in the working directory.
QUERY = """import glob, pandas as pd
ref = pd.concat(pd.read_csv(f, dtype={"GEOID": str}) for f in glob.glob("*-coverage-gap.csv"))
t = pd.read_csv("discovery/out/tract_metrics_all.csv", dtype={"GEOID": str}).merge(ref, on="GEOID")
q4 = t[t.whp_q == "Q4"].assign(egress_gap=t.est_pop_pocket50 / t.pop_total)
print(q4[q4.egress_gap > 0.2].coverage_gap_score.mean(), q4[q4.egress_gap == 0].coverage_gap_score.mean())"""


def load():
    s = pd.read_csv(ROOT / "subs" / f"{MODEL}.csv", dtype={"GEOID": str})
    t = pd.read_parquet(OUT / "tract_metrics_all.parquet")
    d = t.merge(s, on="GEOID", how="left", validate="1:1")
    assert d.coverage_gap_score.notna().all(), "populated tract without a prediction"
    d["egress_gap"] = (d.est_pop_pocket50 / d.pop_total).clip(0, 1)
    d["rural"] = d.ur == "Rural"
    d["is_tribal"] = d.tribal == "tribal"
    d["whp_q4"] = d.whp_q.astype(str) == "Q4"
    d["svi_q5"] = d.svi_q.astype(str) == "Q5"
    return d.sort_values("GEOID").reset_index(drop=True)


def worst(score: pd.Series, frac=0.10) -> np.ndarray:
    """Boolean mask of the ceil(frac * n) highest scores; ties broken by GEOID order (the frame is sorted)."""
    k = int(np.ceil(frac * len(score)))
    order = np.lexsort((np.arange(len(score)), -score.values))
    m = np.zeros(len(score), bool)
    m[order[:k]] = True
    return m


def pct_rank(score: pd.Series) -> np.ndarray:
    return 100 * (score.rank(method="first") - 1).values / (len(score) - 1)


def main():
    d = load()
    print(f"{MODEL}: {len(d)} tracts; egress_gap mean {d.egress_gap.mean():.4f}, "
          f"> 0 in {(d.egress_gap > 0).sum()} tracts, > 20% in {(d.egress_gap > 0.2).sum()}")
    rows = []

    def add(weight, scope, measure, value):
        rows.append(dict(model=MODEL, weight=weight, scope=scope, measure=measure, value=float(value)))

    groups = {"rural": "rural", "tribal": "is_tribal", "WHP Q4": "whp_q4", "SVI Q5": "svi_q5"}
    movers = []
    scopes = [("pooled", d.index.values)] + [(f"region {r}", sub.index.values) for r, sub in d.groupby("region")]
    for scope, idx in scopes:
        sub = d.loc[idx]
        old = worst(sub.coverage_gap_score)
        add("today", scope, "tracts", len(sub))
        add("today", scope, "worst_decile_tracts", old.sum())
        pk, pop = sub.est_pop_pocket50.values, sub.pop_total.values.astype(float)
        q4 = sub.whp_q4.values
        add("today", scope, "pocket_residents_share_in_worst_decile", pk[old].sum() / pk.sum())
        add("today", scope, "all_residents_share_in_worst_decile", pop[old].sum() / pop.sum())
        add("today", scope, "whp_q4_pocket_residents_share_in_worst_decile", pk[old & q4].sum() / pk[q4].sum())
        add("today", scope, "whp_q4_residents_share_in_worst_decile", pop[old & q4].sum() / pop[q4].sum())
        for g, col in groups.items():
            add("today", scope, f"{g}_tracts_in_worst_decile", sub[col].values[old].sum())
        r_old = pct_rank(sub.coverage_gap_score)
        for wl, w in WEIGHTS.items():
            new_score = (1 - w) * sub.coverage_gap_score + w * sub.egress_gap
            new = worst(new_score)
            enter, leave = new & ~old, old & ~new
            add(wl, scope, "worst_decile_tracts", new.sum())
            add(wl, scope, "changed_tracts", enter.sum())
            add(wl, scope, "changed_share_of_worst_decile", enter.sum() / old.sum())
            add(wl, scope, "pocket_residents_share_in_worst_decile", pk[new].sum() / pk.sum())
            add(wl, scope, "all_residents_share_in_worst_decile", pop[new].sum() / pop.sum())
            add(wl, scope, "whp_q4_pocket_residents_share_in_worst_decile", pk[new & q4].sum() / pk[q4].sum())
            add(wl, scope, "whp_q4_residents_share_in_worst_decile", pop[new & q4].sum() / pop[q4].sum())
            for g, col in groups.items():
                add(wl, scope, f"{g}_tracts_in_worst_decile", sub[col].values[new].sum())
            r_new = pct_rank(new_score)
            for g, col in groups.items():
                m = sub[col].values
                add(wl, scope, f"{g}_mean_rank_shift_pctpts", (r_new - r_old)[m].mean())
            for lab, msk in (("entering", enter), ("leaving", leave)):
                s2 = sub[msk]
                add(wl, scope, f"{lab}_n", len(s2))
                add(wl, scope, f"{lab}_mean_egress_gap", s2.egress_gap.mean() if len(s2) else np.nan)
                add(wl, scope, f"{lab}_mean_score_today", s2.coverage_gap_score.mean() if len(s2) else np.nan)
                for g, col in groups.items():
                    add(wl, scope, f"{lab}_share_{g}", s2[col].mean() if len(s2) else np.nan)
                add(wl, scope, f"{lab}_median_whp", s2.usfs_WHP_mean.median() if len(s2) else np.nan)
                if scope == "pooled":
                    movers.append(s2.assign(weight=wl, move=lab)[
                        ["weight", "move", "GEOID", "region", "tract_locality", "pop_total", "est_pop_pocket50",
                         "egress_gap", "coverage_gap_score", "ur", "tribal", "whp_q", "svi_q", "usfs_WHP_mean"]])
            if scope == "pooled":
                for r in sorted(d.region.unique()):
                    rm = (sub.region == r).values
                    add(wl, f"pooled decile, {r}", "changed_tracts", (enter & rm).sum())

    # WHP-Q4 contrast that the organisers can test on the hidden scores (> 20% of residents in pockets vs none)
    q4 = d[d.whp_q4]
    hi, none = q4.egress_gap > 0.2, q4.egress_gap == 0
    add("today", "WHP Q4", "n_tracts_gt20", hi.sum())
    add("today", "WHP Q4", "n_tracts_none", none.sum())
    add("today", "WHP Q4", "mean_score_gt20", q4.coverage_gap_score[hi].mean())
    add("today", "WHP Q4", "mean_score_none", q4.coverage_gap_score[none].mean())
    add("today", "WHP Q4", "mean_egress_gap_gt20", q4.egress_gap[hi].mean())
    for wl, w in WEIGHTS.items():
        ns = (1 - w) * q4.coverage_gap_score + w * q4.egress_gap
        add(wl, "WHP Q4", "mean_score_gt20", ns[hi].mean())
        add(wl, "WHP Q4", "mean_score_none", ns[none].mean())
        add(wl, "WHP Q4", "diff_gt20_minus_none", ns[hi].mean() - ns[none].mean())
    add("today", "WHP Q4", "diff_gt20_minus_none", q4.coverage_gap_score[hi].mean() - q4.coverage_gap_score[none].mean())

    S = pd.DataFrame(rows)
    S.to_csv(OUT / f"egress_component{SUFFIX}.csv", index=False)
    pd.concat(movers).to_csv(OUT / f"egress_component_movers{SUFFIX}.csv", index=False)

    pd.set_option("display.width", 220)
    pd.set_option("display.max_rows", 400)
    key = ["worst_decile_tracts", "changed_tracts", "pocket_residents_share_in_worst_decile",
           "all_residents_share_in_worst_decile", "whp_q4_pocket_residents_share_in_worst_decile",
           "rural_tracts_in_worst_decile", "tribal_tracts_in_worst_decile", "WHP Q4_tracts_in_worst_decile",
           "SVI Q5_tracts_in_worst_decile"]
    T = S[S.measure.isin(key)].pivot_table(index=["scope", "measure"], columns="weight", values="value",
                                           aggfunc="first")[["today", "0.2", "1/4", "1/3"]]
    print(T.round(4).to_string())
    M = S[S.scope.eq("pooled") & S.measure.str.contains("rank_shift|entering|leaving")].pivot_table(
        index="measure", columns="weight", values="value", aggfunc="first")[["0.2", "1/4", "1/3"]]
    print(M.round(4).to_string())
    print(S[S.scope.str.startswith("pooled decile")].pivot_table(index="scope", columns="weight", values="value")
          .round(0).to_string())
    print(S[S.scope == "WHP Q4"].pivot_table(index="measure", columns="weight", values="value",
                                             aggfunc="first").round(4).to_string())

    # the organiser query (FINDINGS 4.12b), verbatim, run on the stand-in written as a mock reference file
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d[["GEOID", "coverage_gap_score"]].to_csv(Path(tmp) / f"stand-in-{MODEL}-coverage-gap.csv", index=False)
        run = QUERY.replace('"*-coverage-gap.csv"', repr(str(Path(tmp) / "*-coverage-gap.csv"))).replace(
            '"discovery/out/tract_metrics_all.csv"', repr(str(OUT / "tract_metrics_all.csv")))
        print("organiser query on the stand-in (mean score, > 20% in pockets vs none, WHP Q4):")
        exec(run, {})


if __name__ == "__main__":
    main()
