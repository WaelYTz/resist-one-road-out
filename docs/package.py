"""Code package for the organisers: dist/resist_code.zip with SHA256SUMS.txt inside.

Contents: every git-tracked file except the working notes (NOTES.md, PLAN.md, .claude/), the cached OpenStreetMap
responses (discovery/external/osm_raw, for `07_external_osm.py --offline`), the submitted CSV and probe .npy files (subs/,
rows of subs/log.csv with a public score), the per-tract tables in features/ (for the smoke-test comparison) and the
write-up PDF. Challenge data is not included (download commands in
docs/REPRODUCE.md).
Usage: python -I docs/package.py
"""
import hashlib
import subprocess
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = ("NOTES.md", "PLAN.md", ".claude/")


def files():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    out = [f for f in tracked if f and not f.startswith(EXCLUDE) and (ROOT / f).exists()]
    for cache in ("osm_raw", "acs", "hpms_raw"):        # cached external responses for the --offline reruns
        out += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "discovery" / "external" / cache).rglob("*")) if p.is_file()]
    log = pd.read_csv(ROOT / "subs" / "log.csv").dropna(subset=["public_score"])
    out += [f"subs/{f}" for f in log["file"] if (ROOT / "subs" / f).exists()]
    # probe vectors read by fit.py / greedy.py / appendix.py, and the per-tract tables the smoke test compares with
    out += [f"subs/{Path(f).stem}.npy" for f in log["file"] if (ROOT / "subs" / f"{Path(f).stem}.npy").exists()]
    out += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "features").glob("*.parquet"))]
    if (ROOT / "docs" / "writeup.pdf").exists():
        out.append("docs/writeup.pdf")
    return sorted(set(out))


def main():
    fs = files()
    sums = [f"{hashlib.sha256((ROOT / f).read_bytes()).hexdigest()}  {f}" for f in fs]
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    out = dist / "resist_code.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in fs:
            z.write(ROOT / f, f"resist/{f}")
        z.writestr("resist/SHA256SUMS.txt", "\n".join(sums) + "\n")
    (dist / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n")
    zsha = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"{len(fs)} files -> {out} ({out.stat().st_size / 1e6:.1f} MB), zip sha256 {zsha}")


if __name__ == "__main__":
    main()
