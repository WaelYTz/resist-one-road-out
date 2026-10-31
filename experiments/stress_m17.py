"""Synthetic continuation replay; not validation against challenge labels.

The historical feature/model functions are fixed. In each new 30/70 split a
32-direction baseline is refitted, M15 and M16 are rebuilt using synthetic
aggregate scores, then the proposed update is fitted. This replays the final
updates, not the full adaptive history of earlier submissions. One middle noise
assumption approximates the six-member production ensemble to limit runtime.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from aggregate_calibration import Calibrator, dataset
from gradprobe import directions
from lbcal import SUBS
from structured_calibration import StructuredCalibrator, fit_ensemble, update_covariance


def synthetic_observations(cal, anchor_score):
    cal.s0 = anchor_score
    cal.obs = (anchor_score - cal.S + np.mean(cal.P**2, axis=0)) / 2


def main(repetitions):
    F, keep, log, original, S = dataset()
    base = np.load(SUBS / "m16_refined.npy")
    _, fitted, _ = fit_ensemble(F, keep, log, original, S)
    reference = dict(pooled=fitted[:3].mean(axis=0), grouped=fitted[3:].mean(axis=0))
    _, X, _, _ = directions(F, "m12_blend")
    X = np.column_stack(
        [X]
        + [
            np.load(SUBS / f"{n}_v.npy")
            for n in ["q_m13_divisor", "q_m13_dens", "q_m13_log_pop", "q_m13_cal"]
        ]
    )
    i14 = int(log.index[log.name == "m14_grad"][0])
    i15 = int(log.index[log.name == "m15_robust_v2"][0])
    i16 = int(log.index[log.name == "m16_refined"][0])
    rng = np.random.default_rng(2026102817)
    scenarios = {
        "m16_mean": base[keep],
        "pooled_mean": reference["pooled"][keep],
        "grouped_mean": reference["grouped"][keep],
        "regional_mix": np.where(
            F.region.values[keep] == "eastern-ok",
            reference["grouped"][keep],
            base[keep],
        ),
    }
    report = dict(
        limitations=__doc__, seed=2026102817, repetitions=repetitions, results=[]
    )
    for name, mean in scenarios.items():
        mean = np.clip(mean, 1e-5, 0.8)
        variance = 0.0582**2 * (0.5 + 0.5 * (mean + 0.02) / np.mean(mean + 0.02))
        variance = np.minimum(variance, 0.8 * mean * (1 - mean))
        concentration = mean * (1 - mean) / variance - 1
        changes = []
        for rep in range(repetitions):
            y = rng.beta(mean * concentration, (1 - mean) * concentration)
            pub = np.zeros(len(y), dtype=bool)
            pub[rng.choice(len(y), round(0.3 * len(y)), replace=False)] = True
            yy = np.mean(y[pub] ** 2)
            P = original.copy()
            b = np.clip(X @ np.linalg.lstsq(X[keep][pub], y[pub], rcond=None)[0], 0, 1)
            b[F.water_only.values > 0] = 1
            P[:, i14] = b
            scores = np.mean((P[keep][pub] - y[pub, None]) ** 2, axis=0)
            old = Calibrator(
                F,
                keep,
                log.iloc[: i14 + 1],
                P[:, : i14 + 1],
                scores[: i14 + 1],
                hetero=0.5,
            )
            update_covariance(old, b, 0.5)
            synthetic_observations(old, yy)
            fit = old.solve()
            m15 = np.clip(0.7 * b + 0.3 * fit, 0, 1)
            s15 = np.mean((m15[keep][pub] - y[pub]) ** 2)
            d = m15 - b
            curvature = np.mean(d[keep] ** 2)
            t = np.clip(0.5 * (1 + (scores[i14] - s15) / curvature), 0, 2)
            m16 = np.clip(b + t * d, 0, 1)
            P[:, i15], P[:, i16] = m15, m16
            scores = np.mean((P[keep][pub] - y[pub, None]) ** 2, axis=0)
            predictions = []
            for grouped in (False, True):
                if grouped:
                    c = StructuredCalibrator(
                        F, keep, log, P, scores, hetero=0.5, anchor=m16
                    )
                else:
                    c = Calibrator(F, keep, log, P, scores, hetero=0.5)
                    update_covariance(c, m16, 0.5)
                synthetic_observations(c, yy)
                c.solve()
                predictions.append(np.clip(c.B @ c.w, 0, 1))
            new = np.mean(predictions, axis=0)
            base_public = np.sqrt(np.mean((m16[keep][pub] - y[pub]) ** 2))
            base_private = np.sqrt(np.mean((m16[keep][~pub] - y[~pub]) ** 2))
            row = []
            for a in (0.3, 0.5, 0.7):
                p = m16[keep] + a * (new[keep] - m16[keep])
                row.append(
                    [
                        np.sqrt(np.mean((p[pub] - y[pub]) ** 2)) - base_public,
                        np.sqrt(np.mean((p[~pub] - y[~pub]) ** 2)) - base_private,
                    ]
                )
            changes.append(row)
            if (rep + 1) % 20 == 0:
                print(name, rep + 1, "/", repetitions, flush=True)
        values = np.array(changes)
        for j, a in enumerate((0.3, 0.5, 0.7)):
            private = values[:, j, 1]
            row = dict(
                scenario=name,
                new_weight=a,
                mean_public_change=float(values[:, j, 0].mean()),
                mean_private_change=float(private.mean()),
                private_change_sd=float(private.std()),
                private_improvement_fraction=float(np.mean(private < 0)),
                private_change_90th_percentile=float(np.quantile(private, 0.9)),
            )
            report["results"].append(row)
            print(json.dumps(row), flush=True)
        (ROOT / "experiments" / "m17_synthetic_stress.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=80)
    main(parser.parse_args().repetitions)
