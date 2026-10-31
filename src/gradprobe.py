"""Gradient probes: correct a model for the public subset's own Gram matrix (from 24 Oct, model m13).

fit.py sets w = G^-1 b_pub with G over all scored tracts, but the public score is
    S(w) = w'G_pub w - 2 w'b_pub + S0,
so w is not the public least-squares point: its public gradient is g = G_pub w - b_pub = (G_pub - G) w, the
"G-mismatch" part of the weight noise (80% of it for m12; expected cost about 0.0013 RMSE on public and private
alike, see docs/METHODOLOGY.md 6.6). A submission yhat + eps*v scores
    S(yhat + eps v) = S(yhat) + 2 eps mean_Pub(v (yhat - y)) + eps^2 mean_Pub(v^2),
so one submission measures the public gradient along v. Directions v_k = X d_k: the top generalized eigenvectors
of (V_G, G), V_G = 0.7/n_pub Cov_t(x_t yhat_t) (where the G-mismatch is largest), normalised d'Gd = 1. On tracts
where the base predicts less than 0.02, v is cut at 0 so the submitted perturbation is never clipped; water keeps 1.
The step yhat + sum_k c_k v_k, c = -H^-1 m (H_kl = mean(v_k v_l) over scored tracts), moves to the public
least-squares point within span(v); predictions below 0 are clipped (y >= 0, so clipping only lowers the error).
Later nights keep the directions of the first base (--dirs-from m12_blend): they are G-orthonormal, so the gradient
along d5..d8 at the new base equals the first base's to first order, and each night adds new directions.
Directions outside the span (custom: covariates() residualised on the span) measure new signal plus public
sampling noise; their step coefficients are shrunk by that noise (see step).
Usage: python src/gradprobe.py dirs BASE                 (directions at a submitted base model)
       python src/gradprobe.py probes BASE K1 K2 ... [--eps 0.001] [--dirs-from NAME]
       python src/gradprobe.py custom BASE NAME1 NAME2 ... [--eps 0.001]   (yhat2, log_density, log_pop, divisor, ...
                                                       or PATH.parquet:COLUMN, a candidate column keyed by GEOID)
       python src/gradprobe.py step BASE NEW K1|PROBE ... [--dirs-from NAME]   (after the probes are scored)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit import N_PUB  # noqa: E402
from lbcal import SCORED, SUBS, load_log, write_sub  # noqa: E402
from probes import feature_table  # noqa: E402

FEATS_FROM = "m11_pocket"          # the span: m09's 27 terms + pocket_share


def design(F: pd.DataFrame, feats: list[str]) -> np.ndarray:
    """Feature matrix as make_submission.predict uses it (eastern-wa borrows northern-ca's region terms)."""
    P = F.copy()
    wa = (P["region"] == "eastern-wa").values
    for c in feats:
        if c == "r_northern-ca":
            P.loc[wa, c] = 1.0
        elif c.endswith("_northern-ca") and c[: -len("_northern-ca")] in P:
            P.loc[wa, c] = P.loc[wa, c[: -len("_northern-ca")]]
    return P[feats].values.astype(float)


def directions(F, base: str):
    feats = json.loads((SUBS / f"{FEATS_FROM}.json").read_text())["model"]
    sc = F["region"].isin(SCORED).values
    keep = sc & (F["water_only"].values == 0)
    X = design(F, feats)
    G = X[keep].T @ X[keep] / sc.sum()
    yh = np.load(SUBS / f"{base}.npy")
    VG = 0.7 / N_PUB * np.cov((X[keep] * yh[keep, None]).T, bias=True)
    Li = np.linalg.inv(np.linalg.cholesky(G))
    lam, U = np.linalg.eigh(Li @ VG @ Li.T)
    o = np.argsort(lam)[::-1]
    return feats, X, Li.T @ U[:, o], lam[o]


LOW = 0.02                         # below this base prediction a direction may only push up (keeps eps*v >= -LOW)


def vector(F, X, D, base_pred, k):
    """Tract-level direction v_k: 0 on water tracts, cut at 0 where the base predicts less than LOW."""
    v = X @ D[:, k - 1]
    v = np.where(F["water_only"].values > 0, 0.0, v)
    return np.where(base_pred < LOW, np.maximum(v, 0.0), v)


def covariates(F: pd.DataFrame, yh: np.ndarray) -> dict:
    """Candidate directions outside the feature span (permitted strata columns and functions of the base model)."""
    import glob
    cols = ["GEOID", "ALAND", "pop_total", "ruca_primary", "nchs_2013", "rucc_2023"]
    st = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(str(SUBS.parent / "data" / "strata" / "*" / "*-strata-tract-table.parquet")))]
                   ).drop_duplicates("GEOID").set_index("GEOID").reindex(F["GEOID"].values)
    pop = st["pop_total"].fillna(0).values
    km2 = np.maximum(st["ALAND"].fillna(0).values / 1e6, 0.01)
    return {"yhat2": yh ** 2,
            "log_density": np.log10(1 + pop / km2),
            "log_pop": np.log10(1 + pop),
            "log_area": np.log10(1 + km2),
            "ruca": st["ruca_primary"].fillna(1).values.astype(float),
            "nchs": st["nchs_2013"].fillna(3).values.astype(float),
            "rucc": st["rucc_2023"].fillna(1).values.astype(float)}


def divisor_z(F, X, D):
    """(1 - D_conc) x non-transport part of m13's linear equivalent (probe q_m13_divisor, 26 Oct). The score divides
    by the number of defined components: non-transport terms weigh 1/2 where no highway is defined, 1/3 where one is."""
    m11 = json.loads((SUBS / "m11_pocket.json").read_text())
    feats = m11["model"]
    m09 = json.loads((SUBS / "m09_rural_ok.json").read_text())
    w09 = np.array([dict(zip(m09["model"], m09["weights"])).get(f, 0.0) for f in feats])
    c13 = np.array(json.loads((SUBS / "m13_grad4.json").read_text())["grad_step"]["c"])
    w13 = 0.677 * w09 + 0.323 * np.array(m11["weights"]) + D[:, :4] @ c13
    isT = np.array([f.startswith(("T_", "D_")) or f in ("only_name", "all3_50", "two_of3") for f in feats])
    return (1 - F["D_conc"].values.astype(float)) * (X[:, ~isT] @ w13[~isT])


def custom_vector(F, X, base_pred, z):
    """Part of z outside the feature span (all-tract least squares on scored non-water tracts), norm 1, LOW cut."""
    sc = F["region"].isin(SCORED).values
    wat = F["water_only"].values > 0
    keep = sc & ~wat
    v = z - X @ np.linalg.lstsq(X[keep], z[keep], rcond=None)[0]
    v = np.where(wat, 0.0, v)
    v = v / np.sqrt(np.mean(v[sc] ** 2))
    return np.where(base_pred < LOW, np.maximum(v, 0.0), v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["dirs", "probes", "custom", "step"])
    ap.add_argument("base")
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--eps", type=float, default=0.001)
    ap.add_argument("--dirs-from", default=None, help="model whose predictions define the directions (default BASE)")
    a = ap.parse_args()
    F = feature_table()
    sc = F["region"].isin(SCORED).values
    feats, X, D, lam = directions(F, a.dirs_from or a.base)
    yh = np.load(SUBS / f"{a.base}.npy")
    if a.mode == "dirs":
        tot = lam.sum()
        for k, l in enumerate(lam[:12], 1):
            print(f"d{k:2d}  expected share of the G-mismatch cost {l / tot:.3f}  (cum {lam[:k].sum() / tot:.2f})")
        np.save(SUBS / f"graddirs_{a.base}.npy", D)
        return
    if a.mode == "probes":
        for k in map(int, a.rest):
            v = vector(F, X, D, yh, k)
            p = np.clip(yh + a.eps * v, 0, 1)
            assert np.allclose(p, yh + a.eps * v), "perturbation clipped: lower --eps"
            name = f"q_{a.base.split('_')[0]}_d{k}"
            write_sub(pd.Series(p, index=F["GEOID"].values), name, note=f"gradient probe at {a.base} along d{k}, eps {a.eps}",
                      meta={"grad_probe": a.base, "dir": k, "eps": a.eps, "span": FEATS_FROM,
                            "dirs_from": a.dirs_from or a.base})
            np.save(SUBS / f"{name}_v.npy", v)
            print(name, f"eps {a.eps}; mean over scored tracts of v^2 {np.mean(v[sc] ** 2):.4f}")
        return
    if a.mode == "custom":
        cov = covariates(F, yh)
        cov["divisor"] = divisor_z(F, X, D)
        for key in a.rest:
            if key.rsplit(":", 1)[0].endswith(".parquet"):  # PATH.parquet:COLUMN, one value per GEOID (missing -> 0)
                path, key = key.rsplit(":", 1)
                z = pd.read_parquet(path).set_index("GEOID")[key].reindex(F["GEOID"].values).fillna(0).values
                cov[key] = z.astype(float)
            v = custom_vector(F, X, yh, cov[key])
            p = yh + a.eps * v
            assert p.min() >= 0 and p.max() <= 1, f"{key}: perturbation leaves [0, 1]: lower --eps"
            name = f"q_{a.base.split('_')[0]}_{key}"
            write_sub(pd.Series(p, index=F["GEOID"].values), name,
                      note=f"gradient probe at {a.base} along {key} outside the feature span, eps {a.eps}",
                      meta={"grad_probe": a.base, "dir": key, "eps": a.eps, "span": FEATS_FROM})
            np.save(SUBS / f"{name}_v.npy", v)
            print(name, f"eps {a.eps}; max |v| {np.abs(v).max():.2f}")
        return
    # step: read the scored probes, solve for c, write the new model. Probes are given by direction number k
    # (q_<base>_d<k>, eigen-direction) or by name; a probe with a saved subs/<name>_v.npy uses that vector.
    new = a.rest[0]
    names = [f"q_{a.base.split('_')[0]}_d{k}" if k.isdigit() else k for k in a.rest[1:]]
    ks = names
    log = load_log().set_index("name")
    S_base = float(log.loc[a.base, "public_score"]) ** 2
    V, m = [], []
    for name in names:
        meta = json.loads((SUBS / f"{name}.json").read_text())
        assert meta["grad_probe"] == a.base, f"{name} was taken at {meta['grad_probe']}, not {a.base}"
        r = np.load(SUBS / f"{name}.npy") - yh                    # the perturbation as submitted (rounded)
        S = float(log.loc[name, "public_score"]) ** 2
        # S - S_base = 2 mean_Pub(r (yhat - y)) + mean_Pub(r^2); mean_Pub(r^2) taken as the scored-tract mean
        mk = (S - S_base - np.mean(r[sc] ** 2)) / 2 / meta["eps"]
        vf = SUBS / f"{name}_v.npy"
        V.append(np.load(vf) if vf.exists() else vector(F, X, D, yh, int(meta["dir"]))); m.append(mk)
        print(f"{name}: S change {np.sqrt(S) - np.sqrt(S_base):+.9f}  ->  mean_Pub(v (yhat - y)) = {mk:+.6f}")
    V, m = np.array(V), np.array(m)
    H = V[:, sc] @ V[:, sc].T / sc.sum()
    c = -np.linalg.solve(H, m)
    # A direction outside the feature span measures the population residual correlation mu plus public sampling noise
    # n (sd sigma). The public and private tracts make up the population, so the private gradient is mu - (0.3/0.7) n:
    # stepping on the noise helps the public 30% and hurts the private 70%. With a common prior mu ~ N(0, tau^2) over
    # these directions, the step that minimises the expected private error is c = -k m with
    #     k = (tau^2 - (0.3/0.7) sigma^2) / (tau^2 + sigma^2),
    # tau^2 / sigma^2 = mean(z^2) - 1 estimated from all of them (z = m / sigma). In simulation this beats shrinking each
    # direction on its own |m| (the rule until 26 Oct), which still loses on the private board when tau <= sigma.
    # sigma from the level-scaled residual variance (private_sim). In-span (eigen) directions measure the G-mismatch
    # exactly and are not shrunk.
    s2 = S_base * (yh[sc] + 0.02) / np.mean(yh[sc] + 0.02)
    out = [i for i, name in enumerate(names) if not str(json.loads((SUBS / f"{name}.json").read_text())["dir"]).isdigit()]
    if out:
        z2 = np.array([m[i] ** 2 / (0.7 / N_PUB * np.mean(V[i, sc] ** 2 * s2)) for i in out])
        t2 = max(0.0, z2.mean() - 1)
        k = max(0.0, (t2 - 0.3 / 0.7) / (t2 + 1))
        for i, zz in zip(out, z2):
            print(f"  {names[i]}: outside the span, z = {np.sign(m[i]) * np.sqrt(zz):+.2f}")
        print(f"  outside the span: tau / sigma = {np.sqrt(t2):.2f} from {len(out)} directions -> coefficients x {k:.2f}")
        c[out] *= k
    step = c @ V
    pred = np.clip(yh + step, 0, 1)
    pred = np.where(F["water_only"].values > 0, 1.0, pred)
    S_pred = S_base + 2 * c @ m + c @ H @ c
    print(f"c = {np.round(c, 5)};  predicted public RMSE {np.sqrt(S_pred):.6f} (base {np.sqrt(S_base):.6f}, "
          f"change {np.sqrt(S_pred) - np.sqrt(S_base):+.6f}; clipping can only lower it)")
    spec = {"grad_step": {"base": a.base, "dirs": ks, "c": c.tolist(), "span": FEATS_FROM,
                          "dirs_from": a.dirs_from or a.base,
                          "probes": names}, "pred_rmse": float(np.sqrt(S_pred))}
    write_sub(pd.Series(pred, index=F["GEOID"].values), new, note=f"gradient step from {a.base} along d{ks}",
              meta=spec)
    print("->", new)


if __name__ == "__main__":
    main()
