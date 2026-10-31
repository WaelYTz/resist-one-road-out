"""Private-board estimator: how a model fitted on the public 30% should score on the hidden 70%, without a submission.

Our weights are w = G^-1 b_hat, where b_hat = mean_Pub(x y) comes from the public subset only, so the fit chases
the public tracts' own noise: their score looks better by tr(G^-1 M) / n_pub and the private score worse by about
as much (M = mean(x x' sigma^2), sigma^2 = residual variance), i.e.
    E[private MSE] - E[public MSE] ~ 2 tr(G^-1 M) / n_pub     (homoscedastic: 2 sigma^2 k / n_pub)
The other part of the weight noise (the public subset's own mix of tracts, G_pub != G) moves both halves alike.
sigma^2 is m07's predicted MSE, either flat or proportional to the predicted level (the gap is spiky where large).
A Monte Carlo check draws synthetic targets (m07 + noise), random 30/70 splits, refits and scores both halves.
--screen (no slot needed): for a feature not yet probed, the part m07 cannot already express (residual on m07's
features), the extra private cost of one more fitted weight, the effect size d at which a probe breaks even, and
the expected private RMSE gain if the feature's true effect is d (d = residual mean where the feature is 1).
Usage: python src/private_sim.py [--mc 200] [--add feat ...] [--screen feat ...]
       (models: every water-fixed subs/m*.json; --add: m07 + probed feats)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit import N_PUB, probe_moments, solve  # noqa: E402
from lbcal import SCORED, SUBS  # noqa: E402
from probes import feature_table  # noqa: E402

FRAC = 0.3
REF = "m07_water_fix"


def penalty(X: np.ndarray, sig2: np.ndarray) -> float:
    """2 tr(G^-1 M) / n_pub: expected private-minus-public MSE of a least-squares fit on public moments."""
    n = len(X)
    G = X.T @ X / n
    M = (X * sig2[:, None]).T @ X / n
    return float(2 * np.trace(np.linalg.solve(G, M)) / N_PUB)


def private_objective(F, mom):
    """feats -> (predicted public RMSE, expected private RMSE) with m07's level-scaled residual variance."""
    sc = F["region"].isin(SCORED).values & (F["water_only"].values == 0)
    ref = json.loads((SUBS / f"{REF}.json").read_text())["model"]
    w_ref, pr_ref = solve(F, mom, ref)
    yhat = np.clip(F.loc[sc, ref].values.astype(float) @ w_ref, 0, 1)
    sig2 = pr_ref ** 2 * (yhat + 0.02) / np.mean(yhat + 0.02)

    def score(feats):
        _, pr = solve(F, mom, feats)
        return pr, float(np.sqrt(pr ** 2 + penalty(F.loc[sc, feats].values.astype(float), sig2)))
    return score


def monte_carlo(X: np.ndarray, yhat: np.ndarray, sig2: np.ndarray, feats_sets: dict, reps: int, seed: int = 20261020):
    """Synthetic targets y = yhat + noise; fit each feature set on a random public 30%; private minus public MSE."""
    rng = np.random.default_rng(seed)
    n = len(yhat)
    out = {k: [] for k in feats_sets}
    for _ in range(reps):
        y = yhat + rng.standard_normal(n) * np.sqrt(sig2)
        pub = rng.random(n) < FRAC
        for k, cols in feats_sets.items():
            Xk = X[:, cols]
            G = Xk.T @ Xk / n
            w = np.linalg.solve(G, Xk[pub].T @ y[pub] / pub.sum())
            e = Xk @ w - y
            out[k].append(np.mean(e[~pub] ** 2) - np.mean(e[pub] ** 2))
    return {k: (float(np.mean(v)), float(np.std(v))) for k, v in out.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mc", type=int, default=0, help="Monte Carlo repetitions (0 = analytic only)")
    ap.add_argument("--add", nargs="*", default=[], help="extra probed features on top of m07")
    ap.add_argument("--screen", nargs="*", default=[], help="candidate features (probed or not) to screen")
    a = ap.parse_args()

    F = feature_table()
    mom = probe_moments(F)
    sc = F["region"].isin(SCORED).values & (F["water_only"].values == 0)
    ref = json.loads((SUBS / f"{REF}.json").read_text())
    models = {}
    for p in sorted(SUBS.glob("m*.json")):
        m = json.loads(p.read_text())
        if m.get("water_fix") and all(f in mom for f in m["model"]):
            models[p.stem] = m["model"]
    models.setdefault(REF, ref["model"])
    for f in a.add:
        assert f in mom, f"not probed yet: {f}"
    if a.add:
        models[f"{REF} + {' + '.join(a.add)}"] = ref["model"] + a.add
    every = sorted({f for fs in models.values() for f in fs} | {f for f in mom if f not in ("const", "water_only")})
    every = [f for f in every if f in F.columns]
    X_all = F.loc[sc, every].values.astype(float)
    col = {f: i for i, f in enumerate(every)}

    w_ref, pr_ref = solve(F, mom, ref["model"])
    yhat = np.clip(F.loc[sc, ref["model"]].values.astype(float) @ w_ref, 0, 1)
    s2 = pr_ref ** 2                 # residual variance at m07's predicted error
    homo = np.full(len(yhat), s2)
    hetero = s2 * (yhat + 0.02) / np.mean(yhat + 0.02)
    # a heavy prober: m07 plus every other probed feature (proxy for a team that fits many more weights)
    models.setdefault("all probed features", [f for f in every if f in mom])

    print("private minus public RMSE expected from fitting on the public 30% (flat / level-scaled noise)")
    print(f"{'model':48s} {'k':>3s} {'pred pub':>9s} {'flat':>9s} {'scaled':>9s} {'exp private':>11s}")
    rows = {}
    for name, fs in models.items():
        fs = [f for f in fs if f in col]
        X = X_all[:, [col[f] for f in fs]]
        try:
            w, pr = solve(F, mom, fs)
        except np.linalg.LinAlgError:
            continue
        ph = penalty(X, homo)
        pe = penalty(X, hetero)
        exp_priv = np.sqrt(pr ** 2 + 0.5 * (ph + pe))
        rows[name] = fs
        print(f"{name[:48]:48s} {len(fs):3d} {pr:9.5f} {np.sqrt(pr**2 + ph) - pr:+9.5f} {np.sqrt(pr**2 + pe) - pr:+9.5f} {exp_priv:11.5f}")
    if a.mc:
        res = monte_carlo(X_all, yhat, hetero, {k: [col[f] for f in v] for k, v in rows.items()}, a.mc)
        print(f"\nMonte Carlo ({a.mc} splits, heteroscedastic noise): private - public MSE (mean +- sd) -> RMSE at {pr_ref:.4f}")
        for k, (mu, sd) in res.items():
            print(f"{k[:48]:48s} {mu:+.2e} +- {sd:.1e}   ~ {np.sqrt(pr_ref**2 + mu) - pr_ref:+.5f} RMSE")

    if a.screen:
        X0 = F.loc[sc, ref["model"]].values.astype(float)
        Q, _ = np.linalg.qr(X0)
        base = penalty(X0, hetero)
        print(f"\nscreen vs {REF} (gain = d^2 E[h_perp^2] - extra private cost; RMSE at {pr_ref:.4f})")
        print(f"{'candidate':34s} {'n>0':>5s} {'orth rms':>8s} {'cost':>8s} {'break-even d':>12s} {'d=0.05':>8s} {'d=0.10':>8s} {'d=0.15':>8s}")
        for f in a.screen:
            h = F.loc[sc, f].values.astype(float)
            hp = h - Q @ (Q.T @ h)
            e2 = float(np.mean(hp ** 2))
            cost = penalty(np.column_stack([X0, h]), hetero) - base
            g = [np.sqrt(pr_ref ** 2) - np.sqrt(max(0.0, pr_ref ** 2 - (d * d * e2 - cost))) for d in (0.05, 0.10, 0.15)]
            print(f"{f[:34]:34s} {int((h > 0).sum()):5d} {np.sqrt(e2):8.4f} {cost:8.1e} {np.sqrt(cost / e2):12.3f} "
                  + " ".join(f"{x:+8.5f}" for x in g))


if __name__ == "__main__":
    main()
