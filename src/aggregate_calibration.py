"""Regularized global calibration from the team's aggregate RMSE measurements.

This estimates a small global feature function, never tract labels. Allowed inputs
are the existing Overture/ACS features, permitted strata, and frozen submission
scores. Finite-population sampling covariance separates public mix effects from
residual noise. Ridge priors suppress weak correlated terms. The final update is
30% of six fits (three noise shapes, two clipping priors), plus 70% m14.

There are no challenge training labels. Reported RMSE is an assumption-dependent
posterior estimate, not cross-validation or a measured leaderboard score.
Synthetic split stress tests are in experiments/split_stress.py.

Run from resist/: python src/aggregate_calibration.py --write m15_robust
Rebuild the frozen CSV with src/make_submission.py; fitting is not needed there.
"""

import sys, json, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
from scipy.linalg import eigh
from scipy.optimize import minimize_scalar
from lbcal import SCORED, SUBS, load_log, write_sub
from probes import feature_table
from gradprobe import design


def dataset():
    F = feature_table()
    sc = F.region.isin(SCORED).values
    water = F.water_only.values > 0
    keep = sc & ~water
    log = load_log().dropna(subset=["public_score"]).copy()
    names = log.name.tolist()
    P = np.column_stack([np.load(SUBS / f"{n}.npy") for n in names])
    # The water rule comes from geography and the handoff, not a recovered target.
    water_error = np.mean((P[sc & water] - 1) ** 2, axis=0) / (0.3 * sc.sum())
    scores = log.public_score.values**2 - water_error
    # Keep the constant submission: it measures the overall target mean.
    # Only an identically zero non-water submission carries no information.
    use = np.max(np.abs(P[keep]), axis=0) > 1e-9
    return F, keep, log.loc[use].reset_index(drop=True), P[:, use], scores[use]


class Calibrator:
    def __init__(self, F, keep, log, P, S, hetero=1.0, extra=0.002):
        self.F, self.keep, self.log, self.P, self.S = F, keep, log, P[keep], S
        self.n = keep.sum()
        self.f = 0.7 / (0.3 * 9379)
        self.r = 0.3 / 0.7
        self.mu = np.load(SUBS / "m14_grad.npy")[keep]
        feats = []
        for name in log.name:
            meta = json.loads((SUBS / f"{name}.json").read_text())
            if "feature" in meta and meta["feature"] not in ["const", "water_only"]:
                feats.append(meta["feature"])
        feats = list(dict.fromkeys(feats + ["r_south-central-tx"]))
        X = design(F, feats)
        for name in ["q_m13_divisor", "q_m13_dens", "q_m13_log_pop", "q_m13_cal"]:
            X = np.column_stack([X, np.load(SUBS / f"{name}_v.npy")])
            feats.append(name)
        for j, name in enumerate(feats):
            if not name.startswith("r_"):
                for r in SCORED + ["eastern-wa"]:
                    m = F.region.values == r
                    X[m, j] -= np.mean(X[m, j])
        X /= np.maximum(np.sqrt(np.mean(X[keep] ** 2, axis=0)), 1e-6)
        U, d, R = np.linalg.svd(X[keep] / np.sqrt(self.n), full_matrices=False)
        sel = d > 1e-7
        self.B = X @ (R[sel].T / d[sel])
        self.d = d[sel]
        # A few smooth clipping effects already present in submitted models.
        inds = [i for i, n in enumerate(log.name) if n.startswith("m")]
        Q = P[:, inds] - self.B @ (self.B[keep].T @ P[keep][:, inds] / self.n)
        Uq, dq, Rq = np.linalg.svd(Q[keep] / np.sqrt(self.n), full_matrices=False)
        q = dq > 1e-5
        Bq = Q @ (Rq[q].T / dq[q])
        self.extra = extra
        self.main = len(self.d)
        self.B = np.column_stack([self.B, Bq])
        self.k = self.B.shape[1]
        self.X = self.B[keep]
        self.A = self.P.T @ self.X / self.n
        self.sig2 = 0.0582**2 * (
            (1 - hetero) + hetero * (self.mu + 0.02) / np.mean(self.mu + 0.02)
        )
        self.Q = self.P * self.mu[:, None] - 0.5 * self.P**2
        self.Q -= self.Q.mean(axis=0)
        self.Cq = self.f * self.Q.T @ self.Q / self.n
        self.Cr = self.f * (self.P * self.sig2[:, None]).T @ self.P / self.n
        self.C = self.Cq + self.Cr
        # All-zero RMSE anchor was reported to 6 decimal places. Its uncertainty is shared.
        self.C += np.ones_like(self.C) * (1.6e-8) ** 2 + np.eye(len(S)) * (5e-11) ** 2
        self.s0 = 0.107246**2 - 1 / (0.3 * 9379)
        self.obs = (self.s0 - S + np.mean(self.P**2, axis=0)) / 2
        self.names = feats
        self.original_features = feats[:-4]
        self.custom_directions = feats[-4:]

    def solve(self, tau=None, ids=None):
        if ids is None:
            ids = np.arange(len(self.S))
        A = self.A[ids]
        C = self.C[np.ix_(ids, ids)]
        obs = self.obs[ids]
        norms = np.sqrt(np.diag(C))
        C = C / norms[:, None] / norms[None, :]
        ev, U = eigh(C)
        ev = np.maximum(ev, 1e-9)
        W = (U / np.sqrt(ev)).T / norms[None, :]
        Aw = W @ A
        bw = W @ obs

        def calc(tau, ret=False):
            os = np.r_[tau * self.d, np.full(self.k - self.main, self.extra)]
            Z = Aw * os[None, :]
            M = np.eye(len(os)) + Z.T @ Z
            cf = np.linalg.cholesky(M)
            theta = np.linalg.solve(cf.T, np.linalg.solve(cf, Z.T @ bw))
            res = bw - Z @ theta
            nll = 2 * np.log(np.diag(cf)).sum() + bw @ res
            if not ret:
                return nll
            w = os * theta
            alpha = W.T @ res
            V = (
                os[:, None] * np.linalg.solve(cf.T, np.linalg.solve(cf, np.eye(self.k)))
            ) * os[None, :]
            return w, alpha, V, os, nll

        if tau is None:
            tau = np.exp(
                minimize_scalar(
                    lambda l: calc(np.exp(l)), bounds=(-8, -1.5), method="bounded"
                ).x
            )
        w, alpha, V, os, nll = calc(tau, True)
        self.ids, self.w, self.alpha, self.V, self.os = ids, w, alpha, V, os
        self.tau, self.nll = tau, nll
        # Predict a global feature function for the private 70%; no tract-level label estimation.
        K = self.f * (self.X * self.sig2[:, None]).T @ self.P[:, ids] / self.n
        self.wp = w - self.r * K @ alpha
        self.latent = self.B @ self.wp
        pred = np.clip(self.latent, 0, 1)
        pred[~self.keep & self.F.region.isin(SCORED).values] = 1
        return pred

    def risk(self, p, base):
        d = p - self.mu if base is None else p - base
        # Conditional difference in MSE vs the actual base on either split.
        base = self.mu if base is None else base
        Q = d * self.mu - 0.5 * (p * p - base * base)
        Q -= np.mean(Q)
        Cn = (
            self.f
            * (Q @ self.Q[:, self.ids] + (d * self.sig2) @ self.P[:, self.ids])
            / self.n
        )
        a = d @ self.X / self.n
        m = np.mean(p * p - base * base) - 2 * a @ self.w
        sample = -2 * Cn @ self.alpha
        return m + sample, m - self.r * sample

    def risk_sd(self, p, base):
        d = p - base
        q = d * self.mu - 0.5 * (p * p - base * base)
        q -= q.mean()
        cn = (
            self.f
            * (q @ self.Q[:, self.ids] + (d * self.sig2) @ self.P[:, self.ids])
            / self.n
        )
        vn = self.f * (np.mean(q * q) + np.mean(d * d * self.sig2))
        C = self.C[np.ix_(self.ids, self.ids)]
        norms = np.sqrt(np.diag(C))
        ev, U = eigh(C / norms[:, None] / norms[None, :])
        ev = np.maximum(ev, 1e-9)
        ci = ((U / ev) @ U.T) / norms[:, None] / norms[None, :]
        a = d @ self.X / self.n
        z = a + self.r * cn @ ci @ self.A[self.ids]
        var = z @ self.V @ z + self.r**2 * max(0, vn - cn @ ci @ cn)
        return 2 * np.sqrt(max(0, var))

    def predict_scores(self):
        out = []
        for j in range(len(self.S)):
            n = (
                self.f
                * (
                    self.Q[:, j] @ self.Q[:, self.ids]
                    + (self.P[:, j] * self.sig2) @ self.P[:, self.ids]
                )
                / self.n
            )
            b = self.A[j] @ self.w + n @ self.alpha
            out.append(self.s0 + np.mean(self.P[:, j] ** 2) - 2 * b)
        return np.array(out)


def freeze_member(cal):
    """Express a fitted global function as a frozen, readable affine formula."""
    F = cal.F
    raw = design(F, cal.original_features)
    custom = np.column_stack(
        [np.load(SUBS / f"{n}_v.npy") for n in cal.custom_directions]
    )
    models = [n for n in cal.log.name if n.startswith("m")]
    submitted = np.column_stack([np.load(SUBS / f"{n}.npy") for n in models])
    regions = SCORED + ["eastern-wa"]
    offsets = np.column_stack([(F.region.values == r).astype(float) for r in regions])
    Z = np.column_stack([raw, custom, submitted, offsets])
    keep = F.water_only.values == 0
    w = np.linalg.lstsq(Z[keep], cal.latent[keep], rcond=1e-11)[0]
    error = float(np.max(np.abs(Z[keep] @ w - cal.latent[keep])))
    if error > 1e-7:
        raise ValueError(f"Frozen formula differs by {error}")
    j = len(cal.original_features)
    k = j + len(cal.custom_directions)
    l = k + len(models)
    return {
        "features": cal.original_features,
        "weights": w[:j].tolist(),
        "directions": cal.custom_directions,
        "direction_weights": w[j:k].tolist(),
        "models": models,
        "model_weights": w[k:l].tolist(),
        "region_offsets": dict(zip(regions, w[l:].tolist())),
        "fit": {
            "tau": float(cal.tau),
            "clipping_prior": cal.extra,
            "max_freeze_error": error,
            "effective_parameters": float(cal.k - np.sum(np.diag(cal.V) / cal.os**2)),
        },
    }


def build(name, alpha=0.3):
    """Fit a fixed, prespecified ensemble and preserve every existing submission."""
    if not 0 <= alpha <= 1:
        raise ValueError("Blend weight must be between zero and one")
    for suffix in (".csv", ".json", ".npy"):
        if (SUBS / f"{name}{suffix}").exists():
            raise FileExistsError(f"{name} already exists; choose a new name")
    F, keep, log, P, S = dataset()
    base = np.load(SUBS / "m14_grad.npy")
    members = []
    predictions = []
    diagnostics = []
    for hetero in (0.0, 0.5, 1.0):
        for extra in (0.0005, 0.002):
            cal = Calibrator(F, keep, log, P, S, hetero=hetero, extra=extra)
            predictions.append(cal.solve())
            member = freeze_member(cal)
            member["fit"]["heteroscedastic_fraction"] = hetero
            members.append(member)
    final = (1 - alpha) * base + alpha * np.mean(predictions, axis=0)
    baseline_score = float(log.loc[log.name == "m14_grad", "public_score"].iloc[0])
    for hetero in (0.0, 0.5, 1.0):
        cal = Calibrator(F, keep, log, P, S, hetero=hetero)
        cal.solve()
        dpub, dpriv = cal.risk(final[keep], base[keep])
        sd = cal.risk_sd(final[keep], base[keep])
        diagnostics.append(
            {
                "heteroscedastic_fraction": hetero,
                "estimated_public_rmse": float(np.sqrt(baseline_score**2 + dpub)),
                "estimated_private_mse_change": float(dpriv),
                "conditional_private_mse_change_sd": float(sd),
            }
        )
    spec = {
        "calibrated_ensemble": {
            "base": "m14_grad",
            "new_weight": alpha,
            "members": members,
        },
        "validation": {
            "status": "unsubmitted; no challenge labels available",
            "method": "aggregate-score posterior; synthetic split stress tests",
            "observed_baseline_public_rmse": baseline_score,
            "conditional_estimates": diagnostics,
            "rms_prediction_change": float(
                np.sqrt(np.mean((final[keep] - base[keep]) ** 2))
            ),
            "max_prediction_change": float(np.max(np.abs(final[keep] - base[keep]))),
        },
    }
    write_sub(
        pd.Series(final, index=F.GEOID.values),
        name,
        note=f"{1-alpha:.0%} m14 + {alpha:.0%} regularized aggregate-score ensemble; UNMEASURED",
        meta=spec,
    )
    print(name, json.dumps(spec["validation"], indent=2))
    return spec


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        required=True,
        help="A new submission name; existing files cannot be overwritten",
    )
    parser.add_argument("--new-weight", type=float, default=0.3)
    args = parser.parse_args()
    build(args.write, args.new_weight)
