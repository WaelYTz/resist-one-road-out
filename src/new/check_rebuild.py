"""End-to-end check of the src/new features and of every probe built from them; writes nothing.

1. Files: every features/new/*.parquet (and research/cbp/cand_*.parquet, research/friday_candidates.parquet) that has a
   counterpart in REBUILT_DIR (same file name, searched recursively) is compared with it: max |diff| per numeric column,
   rows aligned on GEOID (or compared as sorted row sets when GEOID is not a unique key).
2. Probes: for every subs/q_m17_*.json and subs/q_m18_*.json the probe's out-of-span vector is rebuilt from its recorded
   source, taking the source file from REBUILT_DIR when a rebuilt copy exists, and compared with the saved
   subs/<probe>_v.npy and with the submitted values subs/<probe>.npy (round(clip(base + eps v, 0, 1), 6)):
     "source": "<parquet>:<col>"  -> src/new/probe_custom.py (gradprobe.custom_vector of the column at the base)
     "bundle": {...}               -> research/bundles_m18.py (weights and sources as defined in that script)
     "dir": <k> (an integer)       -> src/gradprobe.py probes (eigen-direction k, directions from "dirs_from")
     "dir": <strata covariate>     -> src/gradprobe.py custom (gradprobe.covariates)
Usage: python -I src/new/check_rebuild.py [REBUILT_DIR]     (a few seconds; without REBUILT_DIR only step 2, on the saved files)
Example (rebuild into a temporary folder T with the commands of src/new/README.md, then): python -I src/new/check_rebuild.py T
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from gradprobe import LOW, covariates, custom_vector, directions, vector  # noqa: E402
from lbcal import SCORED, SUBS  # noqa: E402
from probes import feature_table  # noqa: E402

FILES = (sorted((ROOT / "features" / "new").glob("*.parquet")) + sorted((ROOT / "research" / "cbp").glob("cand_*.parquet"))
         + [ROOT / "research" / "friday_candidates.parquet"])


def _canon(df):
    df = df.copy()
    for c in df.columns:
        if not (pd.api.types.is_numeric_dtype(df[c].dtype) or pd.api.types.is_bool_dtype(df[c].dtype)):
            df[c] = df[c].map(lambda x: bytes(x).hex() if isinstance(x, (bytes, bytearray)) else ("<NA>" if pd.isna(x) else str(x)))
    return df


def compare(saved: Path, rebuilt: Path) -> str:
    S, R = _canon(pd.read_parquet(saved)), _canon(pd.read_parquet(rebuilt))
    msg = []
    if list(S.columns) != list(R.columns):
        msg.append(f"columns differ (saved only {sorted(set(S.columns) - set(R.columns))}, "
                   f"rebuilt only {sorted(set(R.columns) - set(S.columns))})")
    if len(S) != len(R):
        msg.append(f"rows {len(S)} vs {len(R)}")
    if "GEOID" in S and "GEOID" in R and S.GEOID.is_unique and R.GEOID.is_unique:
        R = R.set_index("GEOID").reindex(S.GEOID.values).reset_index()
    else:
        cols = [c for c in S.columns if c in R]
        S = S.sort_values(cols, kind="mergesort").reset_index(drop=True)
        R = R.sort_values(cols, kind="mergesort").reset_index(drop=True)
    worst = 0.0
    for c in S.columns:
        if c not in R or len(S) != len(R):
            continue
        x, y = S[c].values, R[c].values
        if all(pd.api.types.is_numeric_dtype(t) or pd.api.types.is_bool_dtype(t) for t in (S[c].dtype, R[c].dtype)):
            x, y = np.asarray(x, float), np.asarray(y, float)
            nan = int((np.isnan(x) != np.isnan(y)).sum())
            d = float(np.nanmax(np.abs(x - y))) if len(x) else 0.0
            worst = max(worst, d)
            if nan:
                msg.append(f"{c}: {nan} NaN mismatches")
        elif (x != y).any():
            msg.append(f"{c}: {int((x != y).sum())} values differ")
    return f"max |diff| {worst:.3g}" + ("; " + "; ".join(msg) if msg else "")


def main():
    rebuilt_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    rebuilt = {}
    if rebuilt_dir is not None:
        for p in sorted(rebuilt_dir.rglob("*.parquet")):
            rebuilt.setdefault(p.name, p)
        print(f"1. saved files vs rebuilt copies in {rebuilt_dir}")
        for f in FILES:
            if f.name in rebuilt:
                print(f"  {f.relative_to(ROOT).as_posix():48s} {compare(f, rebuilt[f.name])}")
        missing = [f.name for f in FILES if f.name not in rebuilt]
        print(f"  not rebuilt (no copy in {rebuilt_dir.name}): {', '.join(missing) if missing else 'none'}")

    F = feature_table()
    G = F["GEOID"].values
    sc = F["region"].isin(SCORED).values
    _, X, _, _ = directions(F, "m12_blend")

    def column(rel, col):
        p = rebuilt.get(Path(rel).name, ROOT / rel)
        z = pd.read_parquet(p).set_index("GEOID")[col].reindex(G).fillna(0).values
        return np.where(sc, z, 0.0), p != ROOT / rel

    src = (ROOT / "research" / "bundles_m18.py").read_text()
    try:
        ns = {}
        exec(src[src.index("S = 0.0578"):src.index("EPS = 0.001")], ns)
    except ValueError as e:
        raise SystemExit("research/bundles_m18.py changed: update the bundle block markers in check_rebuild.py") from e
    bundles, grad_bundles, S, FR = ns["BUNDLES"], ns["GRAD_BUNDLES"], ns["S"], ns["FR"]
    fr_cols = set(pd.read_parquet(rebuilt.get(Path(FR).name, ROOT / FR)).columns)
    print("2. probe vectors (v: vs subs/<probe>_v.npy; submitted: vs subs/<probe>.npy)")
    rows = []
    for jf in sorted(SUBS.glob("q_m1[78]_*.json")):
        meta = json.loads(jf.read_text())
        yh = np.load(SUBS / f"{meta['grad_probe']}.npy")
        used_rebuilt = False
        if "bundle" in meta:
            parts = {**bundles, **grad_bundles}[meta["dir"]]
            V, w = {}, {}
            for c, bd in parts.items():
                rel = FR if c in fr_cols else f"research/cbp/cand_{c}.parquet"
                z, rb = column(rel, c)
                used_rebuilt |= rb
                V[c] = custom_vector(F, X, yh, z)
                w[c] = bd if meta["dir"] in grad_bundles else np.sqrt(2 * S * bd)
            u = sum(w[c] * V[c] for c in parts)
            u = u / np.sqrt(np.mean(u[sc] ** 2))
            v = np.where(yh < LOW, np.maximum(u, 0.0), u)
            what = "bundle " + " + ".join(parts)
        elif "source" in meta:
            rel, col = meta["source"].rsplit(":", 1)
            z, used_rebuilt = column(rel, col)
            v = custom_vector(F, X, yh, z)
            what = meta["source"]
        elif str(meta["dir"]).isdigit():
            _, Xd, Dd, _ = directions(F, meta.get("dirs_from", meta["grad_probe"]))
            v = vector(F, Xd, Dd, yh, int(meta["dir"]))
            what = f"eigen-direction d{meta['dir']} (gradprobe.py probes)"
        else:
            v = custom_vector(F, X, yh, covariates(F, yh)[meta["dir"]])
            what = f"strata covariate {meta['dir']} (gradprobe.py custom)"
        dv = float(np.abs(v - np.load(SUBS / f"{jf.stem}_v.npy")).max())
        sub = SUBS / f"{jf.stem}.npy"
        ds = (float(np.abs(np.round(np.clip(yh + meta["eps"] * v, 0, 1), 6) - np.load(sub)).max())
              if sub.exists() else float("nan"))
        rows.append({"probe": jf.stem, "base": meta["grad_probe"], "feature": what,
                     "from": "rebuilt" if used_rebuilt else "saved", "v max|diff|": dv, "submitted max|diff|": ds})
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 80)
    print(pd.DataFrame(rows).to_string(index=False, float_format=lambda x: f"{x:.2g}"))


if __name__ == "__main__":
    main()
