"""Check score forecasts, prior/noise sensitivity, and the proposed global update.

These are diagnostics of aggregate-score modeling, not held-out target-label
validation. The historical submission functions were adaptively developed.
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from aggregate_calibration import Calibrator, dataset
from lbcal import SUBS
from structured_calibration import StructuredCalibrator, fit_ensemble, update_covariance


def main():
    F, keep, log, P, S = dataset()
    members, fitted, calibrators = fit_ensemble(F, keep, log, P, S)
    base = np.load(SUBS / "m16_refined.npy")
    candidate = 0.7 * base + 0.3 * fitted.mean(axis=0)
    score = float(log.loc[log.name == "m16_refined", "public_score"].iloc[0])
    report = dict(
        limitations=__doc__,
        chronological_forecasts=[],
        sensitivity=[],
        region_changes=[],
    )
    for target, latest in [
        ("m15_robust_v2", "m14_grad"),
        ("m16_refined", "m15_robust_v2"),
    ]:
        stop = int(log.index[log.name == latest][0]) + 1
        for grouped in (False, True):
            if grouped:
                c = StructuredCalibrator(
                    F, keep, log.iloc[:stop], P[:, :stop], S[:stop], anchor=latest
                )
            else:
                c = Calibrator(
                    F, keep, log.iloc[:stop], P[:, :stop], S[:stop], hetero=0.5
                )
                update_covariance(c, latest, 0.5)
            c.solve()
            p = np.load(SUBS / f"{target}.npy")
            b = np.load(SUBS / f"{latest}.npy")
            dp, _ = c.risk(p[keep], b[keep])
            actual_base = float(log.loc[log.name == latest, "public_score"].iloc[0])
            actual_target = float(log.loc[log.name == target, "public_score"].iloc[0])
            row = dict(
                target=target,
                latest=latest,
                grouped=grouped,
                forecast=float(np.sqrt(actual_base**2 + dp)),
                actual=actual_target,
            )
            report["chronological_forecasts"].append(row)
    # Wider sensitivity is fixed in advance, not a search for the best score.
    for variance_scale in (0.5, 1.0, 2.0):
        for grouped in (False, True):
            for prior_sd in ((0.35, 0.75) if grouped else (None,)):
                if grouped:
                    c = StructuredCalibrator(
                        F,
                        keep,
                        log,
                        P,
                        S,
                        variance_scale=variance_scale,
                        group_prior_sd=prior_sd,
                    )
                else:
                    c = Calibrator(F, keep, log, P, S, hetero=0.5)
                    update_covariance(c, "m16_refined", 0.5, variance_scale)
                c.solve()
                dp, dv = c.risk(candidate[keep], base[keep])
                sd = c.risk_sd(candidate[keep], base[keep])
                report["sensitivity"].append(
                    dict(
                        variance_scale=variance_scale,
                        grouped=grouped,
                        group_prior_sd=prior_sd,
                        public_rmse=float(np.sqrt(score**2 + dp)),
                        private_mse_change=float(dv),
                        private_mse_change_sd=float(sd),
                    )
                )
    d = candidate - base
    for region in F.region.unique():
        mask = F.region.values == region
        report["region_changes"].append(
            dict(
                region=region,
                rows=int(mask.sum()),
                mean_change=float(d[mask].mean()),
                rms_change=float(np.sqrt(np.mean(d[mask] ** 2))),
                max_absolute_change=float(np.max(np.abs(d[mask]))),
            )
        )
    mass = d[keep] ** 2
    report["change_concentration"] = dict(
        effective_rows=float(mass.sum() ** 2 / np.sum(mass**2)),
        largest_single_row_fraction=float(mass.max() / mass.sum()),
        rms_change=float(np.sqrt(mass.mean())),
        changed_rows=int(np.count_nonzero(np.round(d, 6))),
    )
    report["effective_parameters"] = [m["fit"]["effective_parameters"] for m in members]
    (ROOT / "experiments" / "m17_validation.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
