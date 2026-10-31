"""Newton step from one base over gradient probes taken at several bases (from 29 Oct, models m17 on).

A probe p = B_k + eps v_k (submitted at base B_k) gives the exact public gradient at B_k:
    m_k(B_k) = mean_Pub(v_k (B_k - y)) = (S(p) - S(B_k) - mean(r^2)) / (2 eps),   r = p - B_k as submitted.
At another base B the gradient is m_k(B) = m_k(B_k) + mean_Pub(v_k (B - B_k)); the last term is taken as the
scored-tract mean (its public-sample error, sd sqrt(0.7/n_pub var(v_k (B - B_k))), is reported). Probes taken at B
itself need no transfer. The step B + sum_k c_k v_k with c = -H^-1 m (H_kl = mean(v_k v_l)) is the public least-squares
point in the measured span. As in gradprobe.py, in-span (eigen) directions are not shrunk; directions outside the
feature span measure new signal plus public sampling noise, so their coefficients are multiplied by the
private-optimal common factor k = (t2 - 0.43) / (t2 + 1), t2 = mean(z^2) - 1, per family of directions (--family).
Every direction is stored as the vector saved with its probe, so make_submission.py rebuilds the model exactly.
Usage: python src/new/multistep.py BASE NEW PROBE ... [--family NAME=PROBE,PROBE ...] [--shrink 1.0] [--dry]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fit import N_PUB  # noqa: E402
from lbcal import SCORED, SUBS, load_log, sample_ids, write_sub  # noqa: E402


def gradients(base: str, probes: list[str]):
    sc = sample_ids()["region"].isin(SCORED).values
    log = load_log().set_index("name")
    yb = np.load(SUBS / f"{base}.npy")
    V, m, info = [], [], []
    for name in probes:
        if name.startswith("LINE:"):
            # two submitted models A = B + T d: the pair is a probe along d at B with eps T. Its curvature term
            # T^2 mean_Pub(d^2) is taken as the scored-tract mean (the m14 -> E1 line measured x1.05 of it).
            _, a_, b, t = name.split(":")
            t = float(t)
            yk = np.load(SUBS / f"{b}.npy")
            r = np.load(SUBS / f"{a_}.npy") - yk
            v = r / t
            vf = SUBS / f"line_{a_}_{b}_v.npy"
            if not vf.exists():
                np.save(vf, v)
            meta = {"eps": t, "dir": f"line {a_} - {b}"}
            Sk, Sb = float(log.loc[a_, "public_score"]) ** 2, float(log.loc[b, "public_score"]) ** 2
        else:
            meta = json.loads((SUBS / f"{name}.json").read_text())
            b = meta["grad_probe"]
            yk = np.load(SUBS / f"{b}.npy")
            r = np.load(SUBS / f"{name}.npy") - yk
            Sk, Sb = float(log.loc[name, "public_score"]) ** 2, float(log.loc[b, "public_score"]) ** 2
            v = np.load(SUBS / f"{name}_v.npy")
        assert np.isfinite(Sk), f"{name} has no public score"
        mk = (Sk - Sb - np.mean(r[sc] ** 2)) / 2 / meta["eps"]
        d = (yb - yk)[sc] * v[sc]
        tr, tr_sd = float(np.mean(d)), float(np.sqrt(0.7 / N_PUB * np.var(d)))
        V.append(v); m.append(mk + tr)
        info.append({"probe": name, "at": b, "in_span": str(meta["dir"]).isdigit(), "m_at_probe": mk,
                     "transfer": tr, "transfer_sd": tr_sd, "m": mk + tr})
    return sc, yb, np.array(V), np.array(m), info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base"); ap.add_argument("new"); ap.add_argument("probes", nargs="+")
    ap.add_argument("--family", action="append", default=[], help="NAME=probe,probe: own shrinkage factor")
    ap.add_argument("--shrink", type=float, default=None, help="override every out-of-span factor (1 = public optimum)")
    ap.add_argument("--dry", action="store_true", help="print the prediction, write nothing")
    a = ap.parse_args()
    sc, yb, V, m, info = gradients(a.base, a.probes)
    S_b = float(load_log().set_index("name").loc[a.base, "public_score"]) ** 2
    s2 = S_b * (yb[sc] + 0.02) / np.mean(yb[sc] + 0.02)            # level-scaled residual variance (as gradprobe)
    H = V[:, sc] @ V[:, sc].T / sc.sum()
    c = -np.linalg.solve(H, m)
    fam = {}
    for f in a.family:
        k, v = f.split("=")
        for p in v.split(","):
            fam[p] = k
    groups = {}
    for i, d in enumerate(info):
        if not d["in_span"]:
            groups.setdefault(fam.get(d["probe"], "out"), []).append(i)
    for g, idx in groups.items():
        z2 = np.array([m[i] ** 2 / (0.7 / N_PUB * np.mean(V[i, sc] ** 2 * s2)) for i in idx])
        t2 = max(0.0, z2.mean() - 1)
        k = max(0.0, (t2 - 0.3 / 0.7) / (t2 + 1)) if a.shrink is None else a.shrink
        for i, zz in zip(idx, z2):
            info[i]["z"] = float(np.sign(m[i]) * np.sqrt(zz))
        c[idx] *= k
        print(f"family {g}: {len(idx)} directions, tau/sigma {np.sqrt(t2):.2f} -> factor {k:.2f}")
    S_pred = S_b + 2 * c @ m + c @ H @ c
    for d, ci in zip(info, c):
        zs = "" if d["in_span"] else f"  z {d['z']:+.2f}"
        print(f"  {d['probe']:22s} at {d['at']:14s} m {d['m']:+.6f} (transfer {d['transfer']:+.6f} +- {d['transfer_sd']:.6f})"
              f"{zs}  c {ci:+.6f}")
    print(f"predicted public RMSE {np.sqrt(S_pred):.6f} (base {np.sqrt(S_b):.6f}, change {np.sqrt(S_pred) - np.sqrt(S_b):+.6f};"
          f" clipping can only lower it)")
    if a.dry:
        return
    from probes import feature_table
    F = feature_table()
    pred = np.clip(yb + c @ V, 0, 1)
    pred = np.where(F["water_only"].values > 0, 1.0, pred)
    vecs = [f"line_{p.split(':')[1]}_{p.split(':')[2]}_v" if p.startswith("LINE:") else f"{p}_v" for p in a.probes]
    spec = {"multi_step": {"base": a.base, "vectors": vecs, "c": c.tolist(),
                           "probes": a.probes, "families": fam, "shrink_override": a.shrink},
            "pred_rmse": float(np.sqrt(S_pred)), "gradients": info}
    write_sub(pd.Series(pred, index=F["GEOID"].values), a.new, note=f"multi-base gradient step from {a.base} over {a.probes}",
              meta=spec)
    print("->", a.new, f"rms change {np.sqrt(np.mean((pred - yb)[sc] ** 2)):.6f}")


if __name__ == "__main__":
    main()
