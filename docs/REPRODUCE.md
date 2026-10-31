# Reproducing every result

Team **resist** · Bias Bounty Mapping Equity Challenge. All commands run from the repository root. They are written
for bash (Linux, macOS, Git Bash on Windows); PowerShell equivalents are given where the syntax differs.

**Where to get the code.** github.com/WaelYTz/resist-one-road-out: the full code of Parts I and II is published there
at the close of submissions. **Code package.** `dist/resist_code.zip` (built by `python docs/package.py`) contains
the code, the frozen JSON spec, CSV and probe vectors (`.npy`) of every submission, the per-tract tables in
`features/`, the cached external responses and this write-up; `SHA256SUMS.txt` inside it lists the SHA-256 of every
file. The challenge data itself is not included: section 1 downloads it.

## 1. Setup (once)

```bash
pip install -r requirements.txt     # Python 3.11.9; duckdb 1.5.6 (spatial), pandas, numpy, pyarrow, scipy, ...
pip install awscli                  # only for the download below; no AWS account is needed
aws s3 sync s3://us-west-2.opendata.source.coop/humane-intelligence/bias-bounty-mapping-equity-challenge/reference/ data/reference/ --no-sign-request
aws s3 sync s3://us-west-2.opendata.source.coop/humane-intelligence/bias-bounty-mapping-equity-challenge/strata/ data/strata/ --no-sign-request
```

DuckDB installs its spatial extension on first use; nothing else is downloaded. `docs/DATA_MANIFEST.md` lists the 163
input files (4.60 GB) with size and SHA-256 (`python docs/data_manifest.py`); none is a removed reference layer.

## 2. Four-minute smoke test (one region)

```bash
python run_all.py --out features_smoke --regions eastern-wa   # ~4 min on a laptop (+ fire3, not timed)
```

It rebuilds the 9 tables of eastern-wa into `features_smoke/` and compares them column by column with `features/`,
so **it needs `features/` first** (unzip the code package, or run `python run_all.py` once). It ends with
`IDENTICAL up to float summation order` (tolerance 1e-6; differences seen at most 7.7e-9).

## 3. Full rebuild and the submitted files

```bash
python run_all.py --out features_check        # all 5 regions, 9 steps, 45 tables (table below)
BB_FEATURES_DIR=features_check python src/make_submission.py subs/m04_whp_rural_fire.json --out m04.csv \
  --check subs/m04_whp_rural_fire.csv
sha256sum m04.csv
```

PowerShell: `$env:BB_FEATURES_DIR = "features_check"; python src/make_submission.py ...` and
`Get-FileHash m04.csv -Algorithm SHA256`.

**Models m11 and later also need `discovery/out/tract_metrics_all.parquet`**, the per-tract pocket table of Part II
(`pocket_share`). It is in neither `features/` nor the code package; build it with the Part II scripts 01–03
(section 5, first three lines; per region 38–253 s for 01 and 33–469 s for 02) before rebuilding m11–m19.

| step | features | bands | pois2 | routes2 | routes4 | links | bcov | routes5 | fire3 | total |
|---|---|---|---|---|---|---|---|---|---|---|
| minutes | 16.3 | 7.2 | 0.3 | 3.1 | 2.9 | 0.2 | 2.8 | 2.3 | not timed | **35.2** + fire3 |

Timed on 14 Oct (`features_check/_timing.csv`), before the ninth step `fire3` existed (20 Oct); per region 4.1
(eastern-wa) to 13.4 min (south-central-tx). That run's 40 tables (8 steps × 5 regions) all matched the stored ones,
and m02, m03 and m04 rebuilt from them are byte-identical to the submitted files.

**Expected SHA-256 of the submitted files.** Every model m01–m19 was rebuilt from `features/` with
`make_submission.py --check` (m01–m18 on 29 Oct, m19 on 31 Oct): 0 rows differ for all. `pandas` writes the platform's line endings; these hashes are of
files written on Windows (CRLF), except m15–m17 (LF, written on another system). On Linux or macOS compare with
`--check`, or convert line endings before hashing.

| model | Zindi ID | public RMSE | SHA-256 |
|---|---|---|---|
| m01_conc_ctyok_school0 | 2U3DVhu6 | 0.070348 | `f8bc3f3216047842c462990fc99e8c6a7bed03e3284d0c0df5581916ea3b149e` |
| m02_hinge_bc_D | t7QWgDPe | 0.063472 | `ee71a18c8d6761c761c56136f1e79b3ea31e0b72e7671ba928ff65449b7f1ef6` |
| m03_name_fire | 3ZYQCHH8 | 0.060198 | `c18ec903d6270eb2797d3d06bd34428d045c436eb2a320cea66e7137c1f31783` |
| m04_whp_rural_fire | CQrBJ6mo | 0.059617 | `ac4b5db6f4a3afae96b99f1500838b6bc8682ac74f11eea2e57a162ab664251f` |
| m05_agree_scale | xoo9HNtQ | 0.059234 | `279bb26fa14bda2056076601a7d7e9b7523c229809f3fb9a17fe7ab10d5f3504` |
| m06_fac_estab | 4Ub4cqvX | 0.059230 | `edb30b62d4b4f9d3ba0fe98f7aa841d5f1142d136f54aed818f305dbb0a01390` |
| m07_water_fix | EqafxjLu | 0.058927 | `8b72835afe0266f2af23ad33d79da730139cd28f60ea80d431bcc5b82d87874a` |
| m08_agree_school | hgSUjPKT | 0.058785 | `173bb76f4bcd4bbc35a25b1042efffdf7f6458a31919eb6818747af9e2301474` |
| m09_rural_ok | B3ysygQB | 0.058646 | `1fe1fea7087eeb7869f2194bd15229456c9920a8dfe207ba9fb55bf2ebe7882d` |
| m10_eb_shrink | aLpYqxdw | 0.058904 | `65264ab6f105690e4e45f2aa049516d067d6f1ea88bf5a974aa0e309ebeb9aa6` |
| m11_pocket | sGKsDyHN | 0.058760 | `1c6412b01151a57a34cbc2185e68ff853c88f6e6d4c0aabc856950a422fd2ea3` |
| m12_blend | NcbMQuid | 0.058609 | `cbea7d132e220436c2136e3f479af7deb15c2fb7681ce0a67ddb605455ed7fef` |
| m13_grad4 | 6vR4BZpx | 0.058277 | `2fd7e37d00346bad860fae43d1c7bd63d14d3e5c1406f032de9523f092f9b63a` |
| m14_grad | bfhfFWEH | 0.058143 | `68eded1d30bcd346ac325d083359e166753d0d4ff72e598f55b52c025dee7032` |
| m15_robust_v2 (LF) | idQTDXMr | 0.057955 | `fa00db8d1ae1b9f45596cbcc462b2acd180329c5c88090d0be8c29a550aeabd0` |
| m16_refined (LF) | 3w13Ltou | 0.057884 | `638414f521ade630925f0cbc0d54c3e488cb7d66407f61bdb0410c1f06201478` |
| m17_robust (LF) | 45zyMpgC | 0.057854 | `bb05b3f9b84764e8c8c68c55fb642261216f261591f8ff73ee6462e9dc408d84` |
| m18_step | omqVn4Zk | 0.057615 | `aa034df041b708abd9377c7d93997adb963787abb6eafe1ee1d45570829db9d9` |
| **m19_step** (final) | **UxWKw4mX** | **0.057590** | `628d30a0ef695b6e83d3dda5d5659a480d57d177c2cbc8b79d05f6315f04922e` |

## 4. Weights from the probe scores

```bash
python src/fit.py r_eastern-ok r_maricopa-az r_northern-ca r_south-central-tx T_conc T_ctyte_m15 T_bc D_conc \
  school0 T_name fire_ev_gap whp_rank fire_gap1b rural --no-water-fix   # m04's 14 weights, exactly
python src/greedy.py 0.0001 m04_whp_rural_fire     # forward selection from a frozen model over every probed feature
python src/ledger.py && python src/appendix.py     # Appendix A2 (feature ledger), then Appendix A
# gradient probes and steps (METHODOLOGY §7 and appendix P3)
python src/gradprobe.py dirs m12_blend                                 # directions and their expected share
python src/gradprobe.py probes m12_blend 1 2 3 4                       # q_m12_d1..d4 (submitted 25 Oct)
python src/gradprobe.py step m12_blend m13_grad4 1 2 3 4 --dirs-from m12_blend      # m13 from the four scores
python src/gradprobe.py step m13_grad4 m14_grad 5 6 7 8 9 q_m13_divisor q_m13_dens q_m13_log_pop q_m13_cal \
  --dirs-from m12_blend
# src/new features behind the q_m17 / q_m18 probes: run order in src/new/README.md (into a scratch folder T), then
python -I src/new/check_rebuild.py T          # compares every rebuilt file and probe vector; writes nothing
# m15-m19 from their frozen specs: no refit, no leaderboard access; each prints "0 differ"
python src/make_submission.py subs/m15_robust_v2.json --check subs/m15_robust_v2.csv
python src/make_submission.py subs/m16_refined.json   --check subs/m16_refined.csv
python src/make_submission.py subs/m17_robust.json    --check subs/m17_robust.csv
python src/make_submission.py subs/m18_step.json      --check subs/m18_step.csv
python src/make_submission.py subs/m19_step.json      --check subs/m19_step.csv      # the final model
python -I src/new/multistep.py m17_robust m18_step LINE:m17_robust:m16_refined:0.3 q_m14_d10 q_m14_d11 \
  q_m14_d12 q_m17_fire_civic q_m17_fire_settle q_m17_cbp_bq q_m17_cbp_blg \
  --family line=LINE:m17_robust:m16_refined:0.3 --family fire=q_m17_fire_civic,q_m17_fire_settle \
  --family cbp=q_m17_cbp_bq,q_m17_cbp_blg --dry                       # m18's step: predicted 0.057613
# m19's step from the five gradients measured at m18 (printed coefficients as in subs/m19_step.json): predicted 0.057590
python -I src/new/multistep.py m18_step m19_step q_m18_d13 q_m18_d14 q_m18_d15 q_m18_d16 q_m18_d17 --dry
```

`fit.py` reads only `subs/log.csv` (public scores of our own submissions) and the probe vectors `subs/*.npy`. Each
vector is exactly `scale × feature` as written by `python src/probes.py p_<feature>`, so it can also be regenerated
from the code. `r_south-central-tx` is never probed: it follows from the constant probe minus the three other
region probes. A step model stores the vector of every direction outside the features (`subs/*_v.npy`), so it
rebuilds without the code that made the direction.

**Known gaps in the m15–m19 code.** The refits `src/aggregate_calibration.py --write m15_robust_v2` and
`src/structured_calibration.py --write m17_robust` read the whole `subs/log.csv` and have no cut-off option: they
reproduce the frozen weights (max difference 5·10⁻⁷) only with the log cut after `m14_grad` (79 usable scores) and
after `m16_refined` without `q_m14_d10..d12` (81 scores). The scripts that built the m17 probe columns (`src/new/`)
first hard-coded folders of another machine; on 29–31 Oct they were given repository-relative paths and an
output-folder argument, `cbp_candidates.py` was made self-contained, `fire_cand_all.py` reconstructs the missing
producer of `cand_all.parquet`, and `friday_candidates.py` rebuilds `research/friday_candidates.parquet`, which no
script produced before. `python -I src/new/check_rebuild.py T`, run after the commands in `src/new/README.md`
rebuild the `src/new` features into a scratch folder `T` from the challenge data, compares each rebuilt file with
the saved one and rebuilds all 18 `q_m17` / `q_m18` probe vectors. On 31 Oct every rebuilt file matched the saved
one (max |diff| ≤ 3·10⁻¹⁶), except 1.5·10⁻⁹ in the `fire_hole_inc` column of `research/friday_candidates.parquet`
when the `research/pois` chain is rebuilt from raw data (DuckDB returns grouped rows in no fixed order); every
probe's submitted values were identical. Hand-set thresholds and multipliers, such as the 1.4 factor in
`cbp_candidates.py`, have no recorded tuning history. The submitted vectors are in `subs/`, so m17 to m19 rebuild
from their frozen specs regardless.

## 5. The Part II pocket table, and the write-up PDFs

Part I needs only the pocket table of Part II (`discovery/out/tract_metrics_all.parquet`, for m11 and later; first
three lines). The last three lines rebuild the figures, the appendices, both PDFs and the code package.

```bash
for r in eastern-ok maricopa-az northern-ca south-central-tx eastern-wa; do
  python discovery/01_islands.py $r; python discovery/02_egress.py $r; done
python discovery/03_stratify.py
python docs/fig_curve.py m04_whp_rural_fire && python docs/fig_diagrams.py && python src/ledger.py && python src/appendix.py
python docs/build_pdf.py && python docs/build_pdf.py --doc   # writeup.pdf (Parts I, II); writeup_documentation.pdf
python docs/package.py              # dist/resist_code.zip + SHA256SUMS.txt (the PDFs need a local Edge or Chrome)
```

In PowerShell, run the two scripts per region in a `foreach` loop. The other Part II scripts, `verify_findings.py`
(re-checks every headline number), seeds and runtimes: Part II §6 (`discovery/FINDINGS.md`). Their offline caches
`discovery/external/{osm_raw, acs, hpms_raw}` ship in the code package; `dins` (for `19_dins.py`) does not.
