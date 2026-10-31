"""Label-free holdout test for "missing facility" predictors (fire stations by default; --kind school for schools).

The facility half of the score spikes where the hidden reference (HIFLD) lists a facility that Overture lacks. We
cannot see HIFLD, but we can hide a random share of Overture's OWN facilities and ask whether a candidate predictor,
computed WITHOUT the hidden ones, points at the tracts that lost their only facility. A predictor that cannot find
hidden Overture stations is unlikely to find the HIFLD-only ones; one that can is worth a single confirming probe.
Caveat: HIFLD-only stations are not a random sample of stations (they are more often small rural or volunteer ones),
so this measures the mechanism, not the leaderboard gain.

Facilities: Overture places with categories.primary in the official list (fire_department; or the six school
categories), merged into one "site" when within MERGE_M of each other (Overture often lists one station 2-3 times).
Per seed: hide FRAC of the sites. Eligible tracts: scored regions, no remaining site inside. Label: a hidden site
inside (that tract's reference count > 0 while Overture's is 0, i.e. a full gap). Scores, averaged over seeds:
  auc          AUC of the candidate alone among eligible tracts
  dll_nats     gain in 5-fold cross-validated log-likelihood per eligible tract, baseline + candidate vs baseline
               (baseline = log population, log land area, rural flag, region dummies, all from permitted strata)
  dbrier       the same as a Brier-score gain (probability^2 units)
  mse_hint     dbrier x 0.17^2 x eligible share: a rough composite-score MSE gain IF HIFLD-only sites behaved like
               hidden Overture ones (0.17 = composite jump of a full fire gap when fire is the only facility type
               and the road gap is defined). Compare with 1.8e-4 MSE (about -0.0016 RMSE).

Module use (candidates are functions of the Holdout object and the boolean mask of REMAINING sites):
    import sys; sys.path.insert(0, "research"); from holdout import Holdout
    H = Holdout("fire")
    print(H.evaluate({"near_km": Holdout.near_km, "my_cand": lambda H, rem: ...}))
    H.T: tract table (GEOID, region, scored, x, y, pop, area_km2, rural), rows in sample-submission order
    H.sx, H.sy, H.site_tract: site coordinates (EPSG:5070 m) and tract row of each site (-1 outside every tract)
    A candidate that ignores rem (static evidence such as civic anchors) is fine: return a per-tract array.
CLI: python research/holdout.py [fire|school] [--seeds 20] [--frac 0.25]
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from features import DATA, REGIONS, SCHOOLS, ref, to5070  # noqa: E402
from lbcal import SCORED  # noqa: E402

CATS = {"fire": "('fire_department')", "school": SCHOOLS}
MERGE_M = {"fire": 150.0, "school": 100.0}
CACHE = ROOT / "research" / "cache"


class Holdout:
    def __init__(self, kind: str = "fire"):
        self.kind = kind
        CACHE.mkdir(parents=True, exist_ok=True)
        tf, sf = CACHE / "holdout_tracts.parquet", CACHE / f"holdout_sites_{kind}.parquet"
        if not tf.exists() or not sf.exists():
            self._build(tf, sf)
        self.T = pd.read_parquet(tf)
        S = pd.read_parquet(sf)
        self.sx, self.sy, self.site_tract = S.x.values, S.y.values, S.tract.values.astype(int)
        self.site_region = S.region.values
        self.nT = len(self.T)

    def _build(self, tf, sf):
        con = duckdb.connect()
        con.sql("LOAD spatial;")
        ts, ss = [], []
        for r in REGIONS:
            order = pd.read_csv(ref(r, "sample-submission.csv"), dtype={"GEOID": str})[["GEOID"]]
            tp = (DATA / "strata" / r / f"{r}-census-tracts.parquet").as_posix()
            t = con.sql(f"""SELECT GEOID, ST_X(ST_PointOnSurface(g)) AS x, ST_Y(ST_PointOnSurface(g)) AS y,
                                   coalesce(pop_total, 0) AS pop, ALAND / 1e6 AS area_km2,
                                   (lower(ur_class) = 'rural')::INT AS rural, ST_AsWKB(g) AS wkb
                            FROM (SELECT *, {to5070()}::GEOMETRY AS g FROM '{tp}')""").df()
            t = order.merge(t, on="GEOID", how="left")
            t["region"] = r
            ts.append(t)
            p = con.sql(f"""SELECT ST_X(g) AS x, ST_Y(g) AS y FROM (
                              SELECT {to5070()}::GEOMETRY AS g FROM '{ref(r, 'overture-pois.parquet')}'
                              WHERE categories."primary" IN {CATS[self.kind]})""").df()
            p["region"] = r
            ss.append(p)
        T = pd.concat(ts, ignore_index=True)
        P = pd.concat(ss, ignore_index=True)
        # merge places within MERGE_M into sites (single-linkage over a KD-tree pair list)
        parent = np.arange(len(P))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i, j in cKDTree(P[["x", "y"]].values).query_pairs(MERGE_M[self.kind]):
            a, b = find(i), find(j)
            if a != b:
                parent[b] = a
        P["site"] = [find(i) for i in range(len(P))]
        S = P.groupby("site").agg(x=("x", "mean"), y=("y", "mean"), region=("region", "first")).reset_index(drop=True)
        # tract of each site (point in polygon, 5070)
        import shapely
        polys = shapely.from_wkb([bytes(b) if b is not None else None for b in T["wkb"].values])
        tree = shapely.STRtree(polys)
        pi, ti = tree.query(shapely.points(S.x.values, S.y.values), predicate="intersects")
        tract = np.full(len(S), -1)
        tract[pi] = ti
        S["tract"] = tract
        T.drop(columns="wkb").to_parquet(tf, index=False)
        S.to_parquet(sf, index=False)
        print(f"holdout cache: {len(T)} tracts, {len(P)} {self.kind} places -> {len(S)} sites", flush=True)

    # ---- built-in candidates -------------------------------------------------------------------------------------
    @staticmethod
    def near_km(H, rem):
        """distance from the tract's point on surface to the nearest remaining site (km)"""
        d, _ = cKDTree(np.c_[H.sx[rem], H.sy[rem]]).query(np.c_[H.T.x.values, H.T.y.values])
        return d / 1000.0

    @staticmethod
    def far_pop(H, rem):
        """fire_far_pop's rule: nearest remaining site 2-8 km away, scaled, populated tracts only"""
        return np.clip((Holdout.near_km(H, rem) - 2) / 6, 0, 1) * (H.T["pop"].values >= 1500)

    @staticmethod
    def n5km(H, rem):
        """number of remaining sites within 5 km (low = coverage hole)"""
        return np.array([len(x) for x in cKDTree(np.c_[H.sx[rem], H.sy[rem]]).query_ball_point(
            np.c_[H.T.x.values, H.T.y.values], 5000.0)], float)

    # ---- evaluation ----------------------------------------------------------------------------------------------
    def baseline(self):
        T = self.T
        B = np.c_[np.log1p(T["pop"].values), np.log1p(T["area_km2"].fillna(0).values), T["rural"].fillna(0).values]
        R = pd.get_dummies(T["region"]).values.astype(float)
        return np.c_[B, R]

    def evaluate(self, cands: dict, seeds: int = 20, frac: float = 0.25) -> pd.DataFrame:
        scored = self.T["region"].isin(SCORED).values
        base = self.baseline()
        rows = []
        for s in range(seeds):
            rng = np.random.default_rng(20261028 + s)
            rem = rng.random(len(self.sx)) >= frac
            inside = self.site_tract >= 0
            n_rem = np.bincount(self.site_tract[inside & rem], minlength=self.nT)
            n_hid = np.bincount(self.site_tract[inside & ~rem], minlength=self.nT)
            el = scored & (n_rem == 0)
            yl = (n_hid[el] > 0).astype(int)
            Xb = base[el]
            ll_b, br_b = self._cv(Xb, yl, s)
            q = yl.mean()                       # reference row: what the baseline itself adds over a constant rate
            rows.append(dict(cand="(baseline vs constant)", seed=s, auc=np.nan,
                             dll_nats=ll_b - (q * np.log(q) + (1 - q) * np.log(1 - q)), dbrier=q * (1 - q) - br_b,
                             eligible_share=el.sum() / scored.sum(), label_rate=q))
            for name, f in cands.items():
                z = np.asarray(f(self, rem), float)[el]
                zz = (z - z.mean()) / (z.std() + 1e-12)
                ll_c, br_c = self._cv(np.c_[Xb, zz], yl, s)
                auc = roc_auc_score(yl, z) if 0 < yl.sum() < len(yl) else np.nan
                rows.append(dict(cand=name, seed=s, auc=auc, dll_nats=ll_c - ll_b, dbrier=br_b - br_c,
                                 eligible_share=el.sum() / scored.sum(), label_rate=yl.mean()))
        R = pd.DataFrame(rows)
        out = R.groupby("cand").agg(auc=("auc", "mean"), dll_nats=("dll_nats", "mean"), dll_sd=("dll_nats", "std"),
                                    dbrier=("dbrier", "mean"), eligible=("eligible_share", "mean"),
                                    label_rate=("label_rate", "mean"))
        out["mse_hint"] = out["dbrier"] * 0.17 ** 2 * out["eligible"]
        return out.sort_values("dll_nats", ascending=False)

    @staticmethod
    def _cv(X, y, seed):
        ll, br = np.zeros(len(y)), np.zeros(len(y))
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(X, y):
            m = LogisticRegression(max_iter=2000, C=10.0).fit(X[tr], y[tr])
            p = np.clip(m.predict_proba(X[te])[:, 1], 1e-6, 1 - 1e-6)
            ll[te] = y[te] * np.log(p) + (1 - y[te]) * np.log(1 - p)
            br[te] = (p - y[te]) ** 2
        return ll.mean(), br.mean()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", nargs="?", default="fire", choices=list(CATS))
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--frac", type=float, default=0.25)
    a = ap.parse_args()
    H = Holdout(a.kind)
    pd.set_option("display.width", 200)
    print(H.evaluate({"near_km": Holdout.near_km, "far_pop": Holdout.far_pop, "n5km": Holdout.n5km},
                     seeds=a.seeds, frac=a.frac).round(5).to_string())
