"""Rebuild a model submission from its frozen weights: no leaderboard access needed.

fit.py --write NAME stores the model as subs/NAME.json: {"model": [feature names], "weights": [...], ...}.
This script recomputes the features from the challenge data (probes.feature_table) and applies the frozen
weights with the same post-processing rules as fit.py (eastern-wa borrows the northern-ca region term,
open-water tracts get `water_only_value`, clip to [0, 1], 6 decimals).
Usage: python src/make_submission.py subs/NAME.json [--out path.csv] [--check subs/NAME.csv]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probes import feature_table  # noqa: E402


SUBS = Path(__file__).resolve().parents[1] / "subs"


def predict(model: dict, F: pd.DataFrame) -> pd.Series:
    if "calibrated_ensemble" in model:
        # Frozen global feature formulas. Rebuilding never refits to leaderboard scores.
        import gradprobe as gp
        g = model["calibrated_ensemble"]
        names = {g["base"]} | {n for member in g["members"] for n in member["models"]}
        frozen = {n: predict(json.loads((SUBS / f"{n}.json").read_text()), F).values for n in names}
        members = []
        for member in g["members"]:
            p = gp.design(F, member["features"]) @ np.asarray(member["weights"])
            for n, weight in zip(member["directions"], member["direction_weights"]):
                p += weight * np.load(SUBS / f"{n}_v.npy")
            for n, weight in zip(member["models"], member["model_weights"]):
                p += weight * frozen[n]
            for region, offset in member["region_offsets"].items():
                p += offset * (F["region"].values == region)
            p = np.where(F["water_only"].values > 0, 1.0, np.clip(p, 0, 1))
            members.append(p)
        pred = (1 - g["new_weight"]) * frozen[g["base"]] + g["new_weight"] * np.mean(members, axis=0)
        return pd.Series(np.round(pred, 6), index=F["GEOID"].values, name="coverage_gap_score")
    if "blend_of" in model:
        # a blend of two submitted models (m12 on): the weighted mean of their final (clipped, rounded) predictions
        parts = [(predict(json.loads((SUBS / f"{n}.json").read_text()), F), a) for n, a in model["blend_of"].items()]
        return pd.Series(np.round(sum(a * p.values for p, a in parts), 6), index=F["GEOID"].values,
                         name="coverage_gap_score")
    if "multi_step" in model:
        # a multi-base gradient step (m17 on, src/new/multistep.py): base model + sum_k c_k v_k with every direction
        # read from the vector saved with its probe, clipped, open water -> 1
        g = model["multi_step"]
        base = predict(json.loads((SUBS / f"{g['base']}.json").read_text()), F).values
        V = np.array([np.load(SUBS / f"{v}.npy") for v in g["vectors"]])
        pred = np.clip(base + np.asarray(g["c"]) @ V, 0, 1)
        pred = np.where(F["water_only"].values > 0, 1.0, pred)
        return pd.Series(np.round(pred, 6), index=F["GEOID"].values, name="coverage_gap_score")
    if "grad_step" in model:
        # a gradient step (m13 on, src/gradprobe.py): base model + sum_k c_k v_k, clipped, open water -> 1.
        # Eigen-directions are recomputed; directions outside the span use the vector saved with their probe.
        import gradprobe as gp
        g = model["grad_step"]
        base = predict(json.loads((SUBS / f"{g['base']}.json").read_text()), F).values
        _, X, D, _ = gp.directions(F, g["dirs_from"])
        V = []
        for name in g["probes"]:
            k = json.loads((SUBS / f"{name}.json").read_text())["dir"]
            V.append(gp.vector(F, X, D, base, int(k)) if str(k).isdigit() else np.load(SUBS / f"{name}_v.npy"))
        pred = np.clip(base + np.asarray(g["c"]) @ np.array(V), 0, 1)
        pred = np.where(F["water_only"].values > 0, 1.0, pred)
        return pd.Series(np.round(pred, 6), index=F["GEOID"].values, name="coverage_gap_score")
    feats, w = model["model"], np.asarray(model["weights"], float)
    P = F.copy()
    wa = (P["region"] == "eastern-wa").values
    # eastern-wa has no probes (and reportedly no public weight): treat it like northern-ca, the most similar
    # scored region (rural West, wildfire + drought), for every region-specific term
    for c in feats:
        if c == "r_northern-ca":
            P.loc[wa, c] = 1.0
        elif c.endswith("_northern-ca") and c[: -len("_northern-ca")] in P:
            P.loc[wa, c] = P.loc[wa, c[: -len("_northern-ca")]]
    yhat = P[feats].values.astype(float) @ w
    yhat = np.where(F["water_only"].values > 0, model.get("water_only_value", 0.0), yhat)
    return pd.Series(np.round(np.clip(yhat, 0, 1), 6), index=F["GEOID"].values, name="coverage_gap_score")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model_json")
    ap.add_argument("--out", default=None)
    ap.add_argument("--check", default=None, help="compare with an existing submission csv")
    a = ap.parse_args()
    model = json.loads(Path(a.model_json).read_text())
    p = predict(model, feature_table())
    if a.check:
        ref = pd.read_csv(a.check, dtype={"GEOID": str}).set_index("GEOID")["coverage_gap_score"]
        diff = (p.reindex(ref.index) - ref).abs()
        print(f"max |diff| vs {a.check}: {diff.max():.2e} over {len(ref)} rows ({int((diff > 1e-6).sum())} differ)")
    if a.out:
        p.rename_axis("GEOID").reset_index().to_csv(a.out, index=False, float_format="%.6f")   # same writer as lbcal.write_sub
        print("->", a.out)


if __name__ == "__main__":
    main()
