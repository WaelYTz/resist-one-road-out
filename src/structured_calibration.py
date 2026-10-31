"""Regularized global calibration with separate priors for feature families.

Uses the same aggregate observations and permitted inputs as M15. Regional
means have a weak prior; transport, facilities, strata, establishment/building
proxies, and the four measured custom directions have separate shrinkage levels.
The levels share a log-scale prior around the pooled empirical-Bayes scale.
No target labels or new data sources are introduced.
"""

import argparse
import json

import numpy as np
import pandas as pd
from scipy.linalg import cho_solve, eigh
from scipy.optimize import minimize

from aggregate_calibration import Calibrator, dataset, freeze_member
from gradprobe import design
from lbcal import SCORED, SUBS, write_sub


def update_covariance(cal, anchor, hetero, variance_scale=1.0):
    """Use a fixed prediction function to approximate sampling covariance."""
    values = (
        np.load(SUBS / f"{anchor}.npy")
        if isinstance(anchor, str)
        else np.asarray(anchor)
    )
    cal.mu = values[cal.keep]
    cal.sig2 = (
        0.0582**2
        * variance_scale
        * (1 - hetero + hetero * (cal.mu + 0.02) / np.mean(cal.mu + 0.02))
    )
    cal.Q = cal.P * cal.mu[:, None] - 0.5 * cal.P**2
    cal.Q -= cal.Q.mean(axis=0)
    cal.Cq = cal.f * cal.Q.T @ cal.Q / cal.n
    cal.Cr = cal.f * (cal.P * cal.sig2[:, None]).T @ cal.P / cal.n
    cal.C = cal.Cq + cal.Cr
    cal.C += np.ones_like(cal.C) * (1.6e-8) ** 2 + np.eye(len(cal.S)) * (5e-11) ** 2


def feature_group(name):
    if name.startswith("r_"):
        return "region"
    if name.startswith("q_"):
        return "custom"
    if name.startswith(("T_", "D_", "only_name", "all3_", "two_of3", "partial_only")):
        return "transport"
    if name.startswith(("fire", "ems", "school", "fac_", "hosp", "f1e0")):
        return "facility"
    if name.startswith(("rural", "whp", "cvi", "svi", "tribal", "heat")):
        return "strata"
    return "establishment_building"


class StructuredCalibrator(Calibrator):
    def __init__(
        self,
        F,
        keep,
        log,
        P,
        S,
        *,
        hetero=0.5,
        extra=0.002,
        anchor="m16_refined",
        variance_scale=1.0,
        group_prior_sd=0.5,
    ):
        super().__init__(F, keep, log, P, S, hetero=hetero, extra=extra)
        update_covariance(self, anchor, hetero, variance_scale)
        self.group_prior_sd = group_prior_sd

        raw = design(F, self.original_features)
        raw = np.column_stack(
            [raw] + [np.load(SUBS / f"{name}_v.npy") for name in self.custom_directions]
        )
        for j, name in enumerate(self.names):
            if not name.startswith("r_"):
                for region in SCORED + ["eastern-wa"]:
                    m = F.region.values == region
                    raw[m, j] -= raw[m, j].mean()
        raw /= np.maximum(np.sqrt(np.mean(raw[keep] ** 2, axis=0)), 1e-6)
        # Each group covariance is in the common orthonormal feature basis.
        projection = self.X.T @ raw[keep] / self.n
        groups = np.array([feature_group(n) for n in self.names])
        self.group_names = sorted(set(groups) - {"region"})
        self.group_cov = {
            g: projection[:, groups == g] @ projection[:, groups == g].T
            for g in sorted(set(groups))
        }

    def solve(self, tau=None, ids=None, group_scales=None):
        # Pooled scale provides a stable centre for the group hyperpriors.
        super().solve(tau=tau, ids=ids)
        pooled_tau = self.tau
        ids = self.ids
        A = self.A[ids]
        C = self.C[np.ix_(ids, ids)]
        norms = np.sqrt(np.diag(C))
        ev, U = eigh(C / norms[:, None] / norms[None, :])
        ev = np.maximum(ev, 1e-9)
        W = (U / np.sqrt(ev)).T / norms[None, :]
        Aw, bw = W @ A, W @ self.obs[ids]
        clipping = np.zeros((self.k, self.k))
        clipping[self.main :, self.main :] = np.eye(self.k - self.main) * self.extra**2
        fixed = 0.15**2 * self.group_cov["region"] + clipping
        H = [Aw @ self.group_cov[g] @ Aw.T for g in self.group_names]
        Hfixed = Aw @ fixed @ Aw.T
        centre = np.log(pooled_tau)

        def objective(log_scales):
            scales2 = np.exp(2 * log_scales)
            M = np.eye(len(ids)) + Hfixed + sum(s * h for s, h in zip(scales2, H))
            factor = np.linalg.cholesky(M)
            inv = cho_solve((factor, True), np.eye(len(ids)))
            a = cho_solve((factor, True), bw)
            penalty = (log_scales - centre) / self.group_prior_sd
            nll = 2 * np.log(np.diag(factor)).sum() + bw @ a + penalty @ penalty
            grad = np.array(
                [2 * s * (np.sum(inv * h.T) - a @ h @ a) for s, h in zip(scales2, H)]
            )
            grad += 2 * (log_scales - centre) / self.group_prior_sd**2
            return float(nll), grad

        if group_scales is None:
            fit = minimize(
                objective,
                np.full(len(H), centre),
                jac=True,
                method="L-BFGS-B",
                bounds=[(-8, -1.5)] * len(H),
                options={"ftol": 1e-11, "gtol": 1e-5},
            )
            if not fit.success and np.max(np.abs(fit.jac)) > 1e-3:
                raise RuntimeError(f"Group fit failed: {fit.message}")
            scales = np.exp(fit.x)
        else:
            scales = np.array([group_scales[g] for g in self.group_names])
        omega = fixed + sum(
            s * s * self.group_cov[g] for s, g in zip(scales, self.group_names)
        )
        M = np.eye(len(ids)) + Aw @ omega @ Aw.T
        factor = np.linalg.cholesky(M)
        a = cho_solve((factor, True), bw)
        self.w = omega @ Aw.T @ a
        self.alpha = W.T @ a
        self.V = omega - omega @ Aw.T @ cho_solve((factor, True), Aw @ omega)
        self.V = (self.V + self.V.T) / 2
        self.nll = objective(np.log(scales))[0]
        self.group_scales = dict(zip(self.group_names, map(float, scales)))
        self.omega = omega
        K = self.f * (self.X * self.sig2[:, None]).T @ self.P[:, ids] / self.n
        self.wp = self.w - self.r * K @ self.alpha
        self.latent = self.B @ self.wp
        pred = np.clip(self.latent, 0, 1)
        pred[~self.keep & self.F.region.isin(SCORED).values] = 1
        return pred


def fit_ensemble(F, keep, log, P, S, base="m16_refined"):
    """Six prespecified members: two prior structures, three noise shapes.

    The full-population posterior mean balances the public and private samples.
    The final 30% blend with the measured base limits the change in predictions.
    """
    members, predictions, calibrators = [], [], []
    for grouped in (False, True):
        for hetero in (0.0, 0.5, 1.0):
            if grouped:
                cal = StructuredCalibrator(
                    F, keep, log, P, S, hetero=hetero, anchor=base
                )
            else:
                cal = Calibrator(F, keep, log, P, S, hetero=hetero)
                update_covariance(cal, base, hetero)
            cal.solve()
            cal.latent = cal.B @ cal.w
            pred = np.clip(cal.latent, 0, 1)
            pred[F.water_only.values > 0] = 1
            member = freeze_member(cal)
            member["fit"]["prior_structure"] = "grouped" if grouped else "pooled"
            member["fit"]["heteroscedastic_fraction"] = hetero
            member["fit"]["covariance_anchor"] = base
            member["fit"]["prediction_target"] = "full_population_posterior_mean"
            if grouped:
                member["fit"]["group_scales"] = cal.group_scales
                member["fit"]["group_log_prior_sd"] = cal.group_prior_sd
                member["fit"]["effective_parameters"] = float(
                    np.trace(np.eye(cal.k) - np.linalg.pinv(cal.omega) @ cal.V)
                )
            members.append(member)
            predictions.append(pred)
            calibrators.append(cal)
    return members, np.array(predictions), calibrators


def build(name, new_weight=0.3):
    if not 0 < new_weight <= 1:
        raise ValueError("new_weight must be in (0,1]")
    for suffix in (".csv", ".json", ".npy"):
        if (SUBS / f"{name}{suffix}").exists():
            raise FileExistsError(f"{name} already exists; use a new name")
    F, keep, log, P, S = dataset()
    base_name = "m16_refined"
    baseline_score = float(log.loc[log.name == base_name, "public_score"].iloc[0])
    if not np.isfinite(baseline_score):
        raise ValueError("The base needs its actual measured score")
    base = np.load(SUBS / f"{base_name}.npy")
    members, predictions, calibrators = fit_ensemble(F, keep, log, P, S, base_name)
    final = (1 - new_weight) * base + new_weight * np.mean(predictions, axis=0)
    diagnostics = []
    for member, cal in zip(members, calibrators):
        dp, dv = cal.risk(final[keep], base[keep])
        sd = cal.risk_sd(final[keep], base[keep])
        diagnostics.append(
            dict(
                prior_structure=member["fit"]["prior_structure"],
                heteroscedastic_fraction=member["fit"]["heteroscedastic_fraction"],
                estimated_public_rmse=float(np.sqrt(baseline_score**2 + dp)),
                estimated_private_mse_change=float(dv),
                conditional_private_mse_change_sd=float(sd),
            )
        )
    spec = dict(
        calibrated_ensemble=dict(
            base=base_name, new_weight=new_weight, members=members
        ),
        validation=dict(
            status="UNMEASURED; no held-out challenge labels",
            method="global aggregate-score calibration with pooled/grouped priors and bounded update",
            actual_base_public_rmse=baseline_score,
            training_scores=dict(zip(log.name, log.public_score.astype(float))),
            conditional_estimates=diagnostics,
            rms_change=float(np.sqrt(np.mean((final[keep] - base[keep]) ** 2))),
            max_change=float(np.max(np.abs(final[keep] - base[keep]))),
        ),
    )
    write_sub(
        pd.Series(final, index=F.GEOID.values),
        name,
        note=f"{1-new_weight:.0%} M16 + {new_weight:.0%} pooled/grouped global calibration; UNMEASURED",
        meta=spec,
    )
    print(json.dumps(dict(name=name, validation=spec["validation"]), indent=2))
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", required=True)
    parser.add_argument("--new-weight", type=float, default=0.3)
    args = parser.parse_args()
    build(args.write, args.new_weight)
