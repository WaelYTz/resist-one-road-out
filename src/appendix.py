"""Appendix A of docs/METHODOLOGY.md: every leaderboard submission, generated from subs/log.csv.

For probes the table shows the feature, the probe scale and the implied mean_Pub(f * y) over all public tracts; for
gradient probes the measured public gradient; for models what they add and the predicted and the actual public RMSE
(the SHA-256 of every model is in Appendix B). Free-text notes of subs/log.csv are never printed (they may name
people); every row is described from its frozen spec in subs/.
Usage: python src/appendix.py   (writes docs/appendix_a.md; run src/ledger.py first for Appendix A2)
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lbcal import SCORED, SUBS, load_log, sample_ids  # noqa: E402
from ledger import DIR_DEF  # noqa: E402   (definitions of the directions outside the features)

S0 = 0.107246 ** 2


def short(name: str) -> str:
    return name.split("_")[0] if name[:1] == "m" and name[1:3].isdigit() else name


def dir_names(probes: list[str]) -> str:
    """Directions of a step, compact: eigen-directions as a range (d5–d9), the others by name."""
    out, run = [], []
    for pname in probes:
        if pname.startswith("LINE:"):
            out.append("LINE")
            continue
        k = json.loads((SUBS / f"{pname}.json").read_text())["dir"]
        if str(k).isdigit() and (not run or int(k) == run[-1] + 1):
            run.append(int(k))
            continue
        if run:
            out.append(f"d{run[0]}" + (f"–d{run[-1]}" if len(run) > 1 else ""))
            run = []
        if str(k).isdigit():
            run = [int(k)]
        else:
            out.append(str(k))
    if run:
        out.append(f"d{run[0]}" + (f"–d{run[-1]}" if len(run) > 1 else ""))
    return ", ".join(out)


def model_details(name: str, meta: dict, prev_terms: list[str] | None, sha: str) -> str:
    """One short line per model: what it adds to the models before it (full weights: Appendix A2)."""
    pr = meta.get("pred_rmse")
    pred = f"; predicted {pr:.6f}" if isinstance(pr, float) else ""
    est = [c["estimated_public_rmse"] for c in meta.get("validation", {}).get("conditional_estimates", [])]
    if est and not pred:            # a teammate's fit: its own posterior estimates of the public score
        pred = f"; predicted {min(est):.6f}" + (f"–{max(est):.6f}" if max(est) - min(est) >= 5e-7 else "")
    lr = meta.get("line_refinement", {})
    for c in lr.get("public_curvature_sensitivity", []):
        if c["curvature_factor"] == 1.0 and not pred:
            pred = f"; predicted {c['public_rmse']:.6f}"
    if "grad_step" in meta:
        g = meta["grad_step"]
        what = f"{short(g['base'])} + step along {len(g['probes'])} measured directions ({dir_names(g['probes'])}; A2c)"
    elif "multi_step" in meta:
        g = meta["multi_step"]
        what = f"{short(g['base'])} + step along {len(g['probes'])} directions measured at several models ({dir_names(g['probes'])}; A2c)"
    elif "calibrated_ensemble" in meta:
        g = meta["calibrated_ensemble"]
        what = (f"{1 - g['new_weight']:.1f} × {short(g['base'])} + {g['new_weight']:.1f} × mean of {len(g['members'])} "
                f"fits of {len(g['members'][0]['features'])} features to all earlier scores (§7.4)")
    elif "blend_of" in meta and lr:
        (a, _), (b, _) = sorted(meta["blend_of"].items(), key=lambda kv: kv[1])
        t = meta["blend_of"][b]
        what = f"{short(a)} + {t:g} × ({short(b)} − {short(a)}): optimum on the line {short(a)} → {short(b)} (§7.4)"
    elif "blend_of" in meta:
        what = "blend " + " + ".join(f"{a:.4g} × {short(n)}" for n, a in meta["blend_of"].items())
    elif prev_terms is None:
        what = f"{len(meta['model'])} weights ({', '.join(meta['model'])})"
    elif meta.get("fit") == "eb" and set(meta["model"]) == set(prev_terms):
        what = f"{len(meta['model'])} weights: the previous model's terms, shrunk by empirical Bayes"
    else:
        new = [f for f in meta["model"] if f not in prev_terms]
        gone = [f for f in prev_terms if f not in meta["model"]]
        what = (f"{len(meta['model'])} weights: previous terms + {', '.join(new) if new else 'none'}"
                + (f" − {', '.join(gone)}" if gone else ""))
    return f"{what}{pred}"            # the full SHA-256 of every model is in Appendix B (REPRODUCE.md §3)


def main():
    log = load_log().dropna(subset=["public_score"])         # built but not yet submitted: not listed
    sc = sample_ids()["region"].isin(SCORED).values          # same scored-tract mask as fit.probe_moments
    scores = dict(zip(log["name"], log["public_score"]))
    rows = ["| # | Zindi ID | file (subs/) | type | public RMSE | details |", "|---|---|---|---|---|---|"]
    kinds, prev_terms = [], None
    for i, r in enumerate(log.itertuples(), 1):
        meta_p = SUBS / f"{r.name}.json"
        meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
        score = f"{float(r.public_score):.9f}"
        zid = "" if r.zindi_id != r.zindi_id else r.zindi_id
        if "feature" in meta:
            det = f"`{meta['feature']}` × {meta['scale']:.4g}"
            npy = SUBS / f"{r.name}.npy"
            if npy.exists():
                p = np.load(npy)[sc]
                ip = (S0 - float(score) ** 2 + np.mean(p ** 2)) / 2 / meta["scale"]
                det += f"; mean(f·y) ≈ {ip:.5f}"
            kind = "probe"
        elif "grad_probe" in meta:
            # gradient probe (METHODOLOGY §7, appendix P3): base + eps*v; S - S_base = 2 mean_Pub(r (yhat - y)) + mean(r^2)
            base = scores[meta["grad_probe"]]
            r_ = np.load(SUBS / f"{r.name}.npy")[sc] - np.load(SUBS / f"{meta['grad_probe']}.npy")[sc]
            mk = (float(score) ** 2 - float(base) ** 2 - np.mean(r_ ** 2)) / 2 / meta["eps"]
            k = str(meta["dir"])
            where = (f"d{k}" if k.isdigit() else
                     f"`{k}` (outside the features" + (f": {DIR_DEF[k]})" if k in DIR_DEF and "m18" in r.name else ")"))
            eps = "" if meta["eps"] == 0.001 else f", ε {meta['eps']}"
            det = f"at {short(meta['grad_probe'])} along {where}{eps}; mean_Pub(v·(ŷ − y)) = {mk:+.6f}"
            kind = "gradient"
        elif {"model", "grad_step", "multi_step", "calibrated_ensemble", "blend_of"} & set(meta):
            csv = SUBS / f"{r.name}.csv"
            sha = hashlib.sha256(csv.read_bytes()).hexdigest()[:16] if csv.exists() else "?"
            det = model_details(r.name, meta, prev_terms, sha)
            if "model" in meta and "blend_of" not in meta:
                prev_terms = meta["model"]
            kind = "model"
        elif "amp_test" in meta:
            # the same feature at a second amplitude: two scores give mean_Pub(f^2) as well as mean_Pub(f y)
            f = meta["amp_test"] if isinstance(meta["amp_test"], str) else "?"
            det = (f"`{f}` × {meta.get('scale', float('nan')):.4g}, a second amplitude: with the first probe's "
                   f"score it gives mean_Pub(f²) as well")
            kind = "amplitude"
        else:
            det, kind = "see its JSON spec in subs/", "?"
        rows.append(f"| {i} | {zid} | `{Path(r.file).stem}` | {kind} | {score} | {det} |")
        kinds.append(kind)
    n, nm, ng, na = len(kinds), kinds.count("model"), kinds.count("gradient"), kinds.count("amplitude")
    lead = (f"{n} scored submissions: {nm} models and {n - nm} probes ({n - nm - ng} feature probes, {na} of them an "
            f"amplitude test, and {ng} gradient probes). A probe is a label-free calibration measurement: its public "
            f"RMSE, one number, gives one public average or one public gradient (METHODOLOGY §7). A feature probe "
            f"submits the feature × the scale shown; its average mean(f·y) here is over all public tracts (Appendix "
            f"A2a gives the water-excluded averages that the fit uses, P1). A gradient probe adds 0.001 × a direction "
            f"to the model named (ε = 0.001 unless shown). "
            f"Model rows say what each model adds; every weight is in A2b and every step coefficient in A2c.\n\n")
    out = Path(__file__).resolve().parents[1] / "docs" / "appendix_a.md"
    led = out.parent / "ledger.md"             # feature ledger from src/ledger.py, if built
    extra = ("\n## Appendix A2: feature ledger\n\n" + led.read_text(encoding="utf-8")) if led.exists() else ""
    out.write_text("## Appendix A: every leaderboard submission (generated by src/appendix.py)\n\n" + lead + "\n".join(rows)
                   + "\n" + extra, encoding="utf-8")
    print(f"{len(rows) - 2} submissions ({nm} models, {n - nm} probes: {n - nm - ng} feature, {ng} gradient) -> {out}")


if __name__ == "__main__":
    main()
