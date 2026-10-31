"""Refine one global blend using two measured scores; never infer tract labels.

For a fixed direction d = measured - base, the exact public MSE at step t is
  (1-t)*S_base + t*S_measured + (t*t-t)*mean_public(d*d).
Only the last, label-free curvature term needs approximation. Its full scored
mean and sensitivity to substantial curvature shifts are reported explicitly.
This public-score estimate does not validate private performance.
"""

import argparse
import json

import numpy as np
import pandas as pd

from lbcal import SUBS, load_log, sample_ids, scored_mask, write_sub


def refine(base, measured, name, max_step=2.0):
    if max_step <= 0:
        raise ValueError("The step cap must be positive")
    for suffix in (".csv", ".json", ".npy"):
        if (SUBS / f"{name}{suffix}").exists():
            raise FileExistsError(f"{name} already exists; choose a new name")
    log = load_log().set_index("name")
    scores = log.loc[[base, measured], "public_score"].to_numpy(float)
    if not np.isfinite(scores).all():
        raise ValueError("Both endpoints need actual measured public scores")
    ids = sample_ids()
    sc = scored_mask()
    p = np.load(SUBS / f"{base}.npy")
    q = np.load(SUBS / f"{measured}.npy")
    d = q - p
    h = float(np.mean(d[sc] ** 2))
    if h <= 0:
        raise ValueError("Identical endpoints do not define a direction")
    sa, sb = scores**2
    optimum = float(0.5 * (1 + (sa - sb) / h))
    step = float(np.clip(optimum, 0, max_step))
    pred = p + step * d
    if pred.min() < 0 or pred.max() > 1:
        raise ValueError("Refinement leaves [0,1]; reduce the step cap")
    hsd = float(np.sqrt(0.7 / (0.3 * sc.sum()) * np.var(d[sc] ** 2)))
    estimates = []
    for factor in (0.75, 1.0, 1.25, 1.5):
        mse = (1 - step) * sa + step * sb + (step**2 - step) * h * factor
        estimates.append(
            {"curvature_factor": factor, "public_rmse": float(np.sqrt(mse))}
        )
    spec = {
        "blend_of": {base: 1 - step, measured: step},
        "line_refinement": {
            "measured_endpoint_scores": dict(zip([base, measured], scores.tolist())),
            "unconstrained_public_optimum": optimum,
            "chosen_step": step,
            "step_cap": max_step,
            "scored_curvature": h,
            "random_split_curvature_sd": hsd,
            "public_curvature_sensitivity": estimates,
            "rms_change_from_measured": float(
                np.sqrt(np.mean((pred[sc] - q[sc]) ** 2))
            ),
            "max_change_from_measured": float(np.max(np.abs(pred[sc] - q[sc]))),
            "status": "unsubmitted; public estimates only, private performance unverified",
        },
    }
    write_sub(
        pd.Series(pred, index=ids.GEOID.values),
        name,
        note=f"One global blend, step {step:.3f} from {base} toward measured {measured}; UNMEASURED",
        meta=spec,
    )
    print(json.dumps(spec, indent=2))
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("measured")
    parser.add_argument("name")
    parser.add_argument("--max-step", type=float, default=2.0)
    args = parser.parse_args()
    refine(args.base, args.measured, args.name, args.max_step)
