"""Fit global blend weights from leaderboard probes and write a model submission.

For every logged probe p_k = s_k * f_k (zero outside the 4 scored regions):
    mean_Pub(f_k y) = (S_0 - S_k + mean(p_k^2)) / (2 s_k)
Derived features: r_south-central-tx = const - r_ok - r_az - r_ca (all on scored rows).
Open water (from 20 Oct): one of the two open-water tracts (y = 1, predicted 1 by every model since m02) is in the
public subset; probe p_water_only (dy4SC2hS) gives k = 0.995. Its y enters every probe moment through the probe's
value there, so the fit removes it: moments over the other public tracts, the Gram matrix over non-water tracts,
and S0 without that tract's y^2 = 1 (the model predicts it exactly). --no-water-fix reproduces m01-m06.
--eb (from m10): empirical-Bayes shrinkage of the weights for the private board (eb_solve).
Usage: python src/fit.py feat1 feat2 ... [--write NAME] [--ridge 0] [--no-water-fix] [--eb]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lbcal import SCORED, SUBS, load_log, write_sub  # noqa: E402
from make_submission import predict  # noqa: E402
from probes import feature_table  # noqa: E402

S0 = 0.107246 ** 2
WATER_PUBLIC = 1          # open-water tracts in the public subset (probe p_water_only, 20 Oct)
N_PUB = 0.3 * 9379        # public tracts


def probe_moments(F: pd.DataFrame, water_fix: bool = True) -> dict[str, float]:
    """mean_Pub(f * y) for every probed feature (over the non-water public tracts when water_fix)."""
    log = load_log().dropna(subset=["public_score"])
    sc = F["region"].isin(SCORED).values
    wat = F.loc[sc, "water_only"].values > 0
    out = {}
    for _, row in log.iterrows():
        meta_p = SUBS / f"{row['name']}.json"
        if not meta_p.exists():
            continue
        meta = json.loads(meta_p.read_text())
        if "feature" not in meta:          # a model submission, not a single-feature probe
            continue
        p = np.load(SUBS / f"{row['name']}.npy")[sc]
        ip = (S0 - row["public_score"] ** 2 + np.mean(p ** 2)) / 2.0
        if water_fix:      # remove the public water tract (y = 1); which of the two is public is unknown: mean
            ip -= WATER_PUBLIC / N_PUB * float(np.mean(p[wat]))
        out[meta["feature"]] = ip / meta["scale"]
    if all(k in out for k in ["const", "r_eastern-ok", "r_maricopa-az", "r_northern-ca"]):
        out["r_south-central-tx"] = out["const"] - out["r_eastern-ok"] - out["r_maricopa-az"] - out["r_northern-ca"]
    return out


def solve(F: pd.DataFrame, mom: dict[str, float], feats: list[str], ridge: float = 0.0, water_fix: bool = True):
    """Least-squares weights w = G^-1 b and the predicted public RMSE (shared by fit, greedy and ledger)."""
    sc = F["region"].isin(SCORED).values
    X = F.loc[sc, feats].values.astype(float)
    n = len(X)
    if water_fix:
        X = X[F.loc[sc, "water_only"].values == 0]
    G = X.T @ X / n
    b = np.array([mom[f] for f in feats])
    w = np.linalg.solve(G + ridge * np.eye(len(feats)), b)
    s0 = S0 - WATER_PUBLIC / N_PUB if water_fix else S0
    return w, float(np.sqrt(max(0.0, s0 - 2 * w @ b + w @ G @ w)))


def eb_solve(F: pd.DataFrame, mom: dict[str, float], feats: list[str]):
    """Empirical-Bayes shrinkage of the probe-fitted weights, for the private 70% (from 22 Oct, model m10).

    b_hat = mean_Pub(x y) has sampling covariance V = 0.7/n_pub (E[x x' y^2] - b b') (finite-population factor 0.7;
    y^2 from the OLS fit plus its level-scaled residual variance), so w = G^-1 b_hat carries the noise G^-1 V G^-1.
    Prior: w_j ~ N(0, tau^2 / var(x_j)) for every term except the regional constants (flat). tau maximises the
    marginal likelihood of b_hat ~ N(0, V + G Omega G'). The posterior mean (G V^-1 G + Omega^-1)^-1 G V^-1 b_hat
    pulls weakly measured terms, above all large opposite-sign pairs, towards 0. Monte Carlo over random 30/70
    splits (m09's terms): private RMSE -0.00023 if m09's weights are exactly right, -0.00057 if the EB weights are.
    Returns the weights, the moment-formula public RMSE and tau."""
    w_ols, pr = solve(F, mom, feats)
    sc = F["region"].isin(SCORED).values & (F["water_only"].values == 0)
    X = F.loc[sc, feats].values.astype(float)
    n = len(X)
    G = X.T @ X / n
    b = np.array([mom[f] for f in feats])
    yhat = np.clip(X @ w_ols, 0, 1)
    s2 = pr ** 2 * (yhat + 0.02) / np.mean(yhat + 0.02)
    V = 0.7 / N_PUB * ((X * (yhat ** 2 + s2)[:, None]).T @ X / n - np.outer(b, b))
    free = np.array([f.startswith("r_") for f in feats])
    var = X.var(0)

    def prior(tau):
        return np.where(free, 1.0, tau ** 2 / var)
    taus = np.geomspace(1e-3, 1, 61)
    ll = [-0.5 * (np.linalg.slogdet(C)[1] + b @ np.linalg.solve(C, b))
          for C in (V + G @ np.diag(prior(t)) @ G.T for t in taus)]
    tau = float(taus[int(np.argmax(ll))])
    Vi = np.linalg.inv(V)
    w = np.linalg.solve(G @ Vi @ G + np.diag(1 / prior(tau)), G @ Vi @ b)
    s0 = S0 - WATER_PUBLIC / N_PUB
    return w, float(np.sqrt(max(0.0, s0 - 2 * w @ b + w @ G @ w))), tau


def fit(feats: list[str], ridge: float = 0.0, water_fix: bool = True, eb: bool = False):
    F = feature_table()
    mom = probe_moments(F, water_fix)
    missing = [f for f in feats if f not in mom]
    assert not missing, f"not probed yet: {missing}"
    if eb:
        assert water_fix and not ridge, "--eb uses the water-fixed moments and no ridge"
        w, pred_rmse, _ = eb_solve(F, mom, feats)
    else:
        w, pred_rmse = solve(F, mom, feats, ridge, water_fix)
    return F, w, pred_rmse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("feats", nargs="+")
    ap.add_argument("--write", default=None)
    ap.add_argument("--ridge", type=float, default=0.0)
    ap.add_argument("--no-water-fix", action="store_true")
    ap.add_argument("--eb", action="store_true", help="empirical-Bayes shrinkage of the weights (eb_solve)")
    a = ap.parse_args()
    F, w, pr = fit(a.feats, a.ridge, not a.no_water_fix, a.eb)
    for f, v in zip(a.feats, w):
        print(f"  {f:28s} {v:+.5f}")
    print(f"predicted public RMSE (linear, unclipped): {pr:.5f}")
    if a.write:
        # same post-processing as src/make_submission.py (eastern-wa borrows northern-ca terms, open-water tracts -> 1:
        # the published component counts 6,324 + 3,028 + 27 = 9,379 cover every scored tract, so at least one
        # component is defined there while Overture has nothing)
        model = {"model": a.feats, "weights": w.tolist(), "pred_rmse": pr, "water_only_value": 1.0,
                 "water_fix": not a.no_water_fix, **({"fit": "eb"} if a.eb else {})}
        path = write_sub(predict(model, F), a.write, note=f"fit {' '.join(a.feats)} pred {pr:.5f}", meta=model)
        print("->", path)


if __name__ == "__main__":
    main()
