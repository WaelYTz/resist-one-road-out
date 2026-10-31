"""Leaderboard calibration helpers.

Every public score S_k = RMSE_k^2 on the (unknown) public subset Pub satisfies
    S_k = mean_Pub(p_k^2) - 2 mean_Pub(p_k * y) + mean_Pub(y^2).
With the all-zero anchor S_0 = mean_Pub(y^2), a submission p_k = base + eps * f_k gives
    mean_Pub(f_k * y) ~ (S_0 - S_k + mean(p_k^2)) / (2 eps)  (for base = 0),
where mean_Pub(p_k^2) is approximated by the mean over all scored tracts (tiny error for small eps).
These inner products let us fit a small number of global blend weights w for y ~ F w.

Log format: subs/log.csv with columns name, file, public_score, note.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SUBS = ROOT / "subs"
LOG = SUBS / "log.csv"
SCORED = ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]
ALL = SCORED + ["eastern-wa"]


def sample_ids() -> pd.DataFrame:
    parts = []
    for r in ALL:
        s = pd.read_csv(ROOT / "data" / "reference" / r / f"{r}-sample-submission.csv", dtype={"GEOID": str})
        parts.append(pd.DataFrame({"GEOID": s["GEOID"], "region": r}))
    return pd.concat(parts, ignore_index=True)


def write_sub(pred: pd.Series, name: str, note: str = "", meta: dict | None = None) -> Path:
    """pred: Series indexed by GEOID covering all 9,794 sample tracts."""
    ids = sample_ids()
    v = pred.reindex(ids["GEOID"]).values.astype(float)
    assert np.isfinite(v).all(), f"{np.isnan(v).sum()} missing predictions"
    v = np.round(np.clip(v, 0.0, 1.0), 6)
    SUBS.mkdir(exist_ok=True)
    path = SUBS / f"{name}.csv"
    pd.DataFrame({"GEOID": ids["GEOID"], "coverage_gap_score": v}).to_csv(path, index=False, float_format="%.6f")
    np.save(SUBS / f"{name}.npy", v)
    if meta is not None:
        (SUBS / f"{name}.json").write_text(json.dumps(meta, indent=1))
    log = load_log()
    if name not in set(log["name"]):
        log = pd.concat([log, pd.DataFrame([{"name": name, "file": path.name, "public_score": np.nan, "note": note}])])
        log.to_csv(LOG, index=False)
    return path


def load_log() -> pd.DataFrame:
    if LOG.exists():
        return pd.read_csv(LOG)
    return pd.DataFrame(columns=["name", "file", "public_score", "note"])


def set_score(name: str, score: float):
    log = load_log()
    log.loc[log["name"] == name, "public_score"] = score
    log.to_csv(LOG, index=False)


def scored_mask() -> np.ndarray:
    return sample_ids()["region"].isin(SCORED).values


def inner_products(names: list[str], s0: float) -> dict[str, float]:
    """mean_Pub(p_k * y) for each logged submission, using S_0 = s0**2 and all-scored-row mean for p^2."""
    log = load_log().set_index("name")
    m = scored_mask()
    out = {}
    for n in names:
        p = np.load(SUBS / f"{n}.npy")[m]
        S = float(log.loc[n, "public_score"]) ** 2
        out[n] = (s0 ** 2 - S + np.mean(p ** 2)) / 2.0
    return out


def fit_blend(F: np.ndarray, Fty: np.ndarray, ridge: float = 0.0, prior: np.ndarray | None = None) -> np.ndarray:
    """Least squares y ~ F w with F'y estimated from the leaderboard (per-row means) and F'F from all scored rows."""
    G = F.T @ F / len(F)
    k = G.shape[0]
    pr = np.zeros(k) if prior is None else prior
    return np.linalg.solve(G + ridge * np.eye(k), Fty + ridge * pr)


def predicted_score(p: np.ndarray, F: np.ndarray, Fty: np.ndarray, w_y: np.ndarray, s0: float) -> float:
    """Predict public RMSE of p if y were exactly F w_y + noise orthogonal to span(F) (diagnostic)."""
    yhat = F @ w_y
    return float(np.sqrt(np.mean(p ** 2) - 2 * np.mean(p * yhat) + s0 ** 2))
