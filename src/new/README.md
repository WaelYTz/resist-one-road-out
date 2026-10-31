# src/new: candidate features behind the m17 and m18 probes

These scripts build the new tract features that the gradient probes `q_m17_*` and `q_m18_*` measure: fire and school
sites, the CBP half (establishment counts), and boundary highway copies. They also check that every saved feature
and probe vector rebuilds from the repository.

**Inputs.** The scripts read only permitted data:

* Overture places, buildings and roads in `data/reference/<region>/`;
* the tract polygons in `data/strata/<region>/<region>-census-tracts.parquet`;
* the feature table of `src/` (`probes.feature_table()`, `data.load()`).

No script reads TIGER, Microsoft building footprints, HIFLD/USGS, CBP or the six excluded strata columns.

**How to run.** Run Python with `python -I` from the repository root. Outputs go to `features/new/` by default, and
intermediates to `features/new/work/`. Every script that writes a feature also accepts an output folder, so a rebuild
can go to a scratch folder (see "Rebuild check").

## Scripts

| Script | Makes | Inputs | Outputs | Runtime |
|---|---|---|---|---|
| `fire_extract.py REGION [WORK]` | point tables for the fire and school sites | Overture places and buildings, tract polygons | `work/fire/{pts,fbld,bgrid,tracts}_<region>.parquet` | 2–5 s per region |
| `fire_sites.py [WORK] [OUT]` | unlisted-fire-station sites (towns, civic anchors, settlements) and the expected fire gap per tract | `work/fire/*` | `fire_sites_all.parquet` | 20 s |
| `fire_cand_all.py [WORK] [OUT]` | inputs of `bld_far` and `town_farlisted_f0`: building-weighted distance to the nearest listed fire place, grid building count, towns whose name-carrying fire place is over 2 km away. Reconstructs a lost producer (see Gaps) | `work/fire/*` | `work/fire/cand_all.parquet` | 15–35 s |
| `fire_screen.py [--sites] [--cand-all] [--out]` | screens the fire candidates against the m11 span (no labels) and saves the finalists times the fire weight `fire_w` | `fire_sites_all.parquet`, `work/fire/cand_all.parquet`, feature table, `subs/m14_grad.npy`, `subs/log.csv` | `cand_unl_gap{,_civic,_settle,_town,_anchor}.parquet`, `cand_bld_far.parquet`, `cand_town_farlisted_f0.parquet` | 2 s |
| `school_sites.py WORK OUT` | the fire-site rule applied to schools | `work/fire/*`, feature table | `cand_school_sites.parquet` | 18 s |
| `cbp_candidates.py [OUT]` | CBP half: `bq_k4`, `blg_c5_urbsp`, `bq_soft`, times the weight `cbp_w` | feature table (`p_n`, `p_src_bq`, `b_large`, `p_fire`, `p_ems`, `p_school`, `ur_class`, `D_conc`) | `cand_bq_k4.parquet`, `cand_blg_c5_urbsp.parquet`, `cand_bq_soft.parquet` | 2 s |
| `boundary/sample2.py REGION [OUT]` | samples each tract boundary every 20 m for Overture highway copies within 30 m, by side and offset | Overture roads, tract polygons | `samp2_<region>.parquet` | OK 1 min, AZ 1.5 min, CA 1 min, TX 3 min |
| `boundary/screen_b.py [--samp] [--out]` | boundary transport-gap variants, screened against the m11 span | `samp2_*.parquet`, feature table, `subs/m17_robust.npy` | `cand_bnd_<k>.parquet` (the names the probe specs cite); regional splits in `work/` | 2 s |
| `friday_candidates.py [OUT]` | assembles the source file of the `q_m18_roads` and `q_m18_fireb` bundles (first assembled by hand) | `research/roads/candidates.parquet`, `research/pois/candidates.parquet`, feature table | `research/friday_candidates.parquet` | 2 s |
| `probe_custom.py BASE NAME PARQUET COL` | a gradient probe along one feature column, outside the span | the feature file, `subs/<BASE>.npy` | `subs/q_<base>_<name>.{csv,npy,json}`, `_v.npy`, a log row (overwrites) | seconds |
| `multistep.py ...` | the m18 Newton step over probes taken at several bases (see its docstring) | `subs/` | `subs/<NEW>.*` (nothing with `--dry`) | 1 s |
| `check_rebuild.py [REBUILT]` | compares rebuilt files with the saved ones, then rebuilds every `q_m17_*` / `q_m18_*` probe vector from its source and compares it with the saved vector and the submitted values. Writes nothing | `features/new/`, `research/cbp/`, `research/friday_candidates.parquet`, `subs/` | printout only | 3 s |

Runtimes are single runs on a 12-core laptop.

## Order

```bash
# fire and school sites (Overture places and buildings, tract polygons)
for r in eastern-ok maricopa-az northern-ca south-central-tx; do python -I src/new/fire_extract.py $r; done
python -I src/new/fire_sites.py                  # -> features/new/fire_sites_all.parquet
python -I src/new/fire_cand_all.py               # -> features/new/work/fire/cand_all.parquet
python -I src/new/fire_screen.py                 # -> features/new/cand_unl_gap*.parquet, cand_bld_far, cand_town_farlisted_f0
python -I src/new/school_sites.py features/new/work/fire features/new/cand_school_sites.parquet
# CBP half (columns the feature table already has)
python -I src/new/cbp_candidates.py              # -> features/new/cand_bq_k4, cand_blg_c5_urbsp, cand_bq_soft
# boundary highway copies (Overture roads, tract polygons)
for r in eastern-ok maricopa-az northern-ca south-central-tx; do python -I src/new/boundary/sample2.py $r; done
python -I src/new/boundary/screen_b.py           # -> features/new/cand_bnd_*.parquet
# research candidates behind q_m18_cbpb / q_m18_c30fac0 (these scripts write into research/cbp/)
for r in eastern-ok maricopa-az northern-ca south-central-tx eastern-wa; do
  python -I research/cbp/extract.py $r; python -I research/cbp/extract_large.py $r; done   # 2-115 s per region
python -I research/cbp/final_cands.py --save     # -> research/cbp/cand_*.parquet
# research candidates behind q_m18_roads (write into research/roads/; run in this order)
python -I research/roads/unsigned.py             # -> unsigned.parquet (1.5 min)
python -I research/roads/edge.py                 # -> edge.parquet (2.5 min)
for r in eastern-ok maricopa-az northern-ca south-central-tx; do python -I research/roads/bcov_run.py $r; done  # 1.5 min each
python -I research/roads/cands_roads.py          # -> candidates.parquet (dT_* columns)
python -I research/roads/variants.py             # + dT_combo, dT_cur_tx, dT_hwyw_ca, dT_front_lo_tx
python -I research/roads/variants2.py            # + dTd_front, dTd_ob2, dTd_hwyw, ...
python -I research/roads/screen_bcrun.py         # + T_bc_w{15,30}_L{232,500,1000}
# research candidates behind q_m18_fireb (write into research/pois/; research/pois/cache/ is not in git)
python -I research/pois/firegeo.py               # -> cache/firegeo_*.parquet (1 min)
python -I research/pois/run_ev1.py               # -> cache/geo_cat.parquet (10 s)
python -I research/pois/build_cands.py           # -> candidates.parquet (fire_hole_inc, fire_anchor_far, ...)
# source file of the roads and fire bundles, from research/roads and research/pois candidates
python -I src/new/friday_candidates.py           # -> research/friday_candidates.parquet
# check: every probe vector rebuilt from these files equals the saved one
python -I src/new/check_rebuild.py
```

Three scripts wrote the probes themselves:

* `probe_custom.py` (single features);
* `research/bundles_m18.py --write` (bundles; it skips a probe whose spec exists);
* `src/gradprobe.py` (`custom` for strata covariates, `probes` for in-span eigen-directions).

`probe_custom.py` and `gradprobe.py` overwrite their `subs/` files, so check a rebuild with `check_rebuild.py` and do
not rerun them.

**What git holds.** `features/` is not in git, and neither are `subs/*.npy` and `subs/*.csv`, except the probe
vectors. The probe specs `subs/q_*.json` and vectors `subs/q_*_v.npy` are in git. So after a fresh rebuild,
`check_rebuild.py` compares against the committed vectors. Where a submitted `subs/<probe>.npy` is absent, it prints
NaN for that comparison.

At the time of writing, some research files are only local: `research/roads/*.parquet` and
`research/pois/candidates.parquet` are untracked, and `research/pois/cache/` is ignored. The commands above rebuild
them. `research/friday_candidates.parquet` and `research/cbp/cand_*.parquet` are committed.

Three scripts read the base predictions: `fire_screen.py`, `screen_b.py` and `check_rebuild.py`. The predictions
`subs/m14_grad.npy`, `subs/m17_robust.npy` and `subs/m18_step.npy` come with the code package
(`dist/resist_code.zip`), with the other submission files.

**Rebuild check without touching `features/new/`.** Give every script a scratch folder `T`, then compare:

```bash
T=/tmp/rebuild; W=$T/work/fire
for r in eastern-ok maricopa-az northern-ca south-central-tx; do python -I src/new/fire_extract.py $r $W; done
python -I src/new/fire_sites.py $W $T/fire_sites_all.parquet
python -I src/new/fire_cand_all.py $W
python -I src/new/fire_screen.py --sites $T/fire_sites_all.parquet --cand-all $W/cand_all.parquet --out $T
python -I src/new/school_sites.py $W $T/cand_school_sites.parquet
python -I src/new/cbp_candidates.py $T
for r in eastern-ok maricopa-az northern-ca south-central-tx; do python -I src/new/boundary/sample2.py $r $T; done
python -I src/new/boundary/screen_b.py --samp $T --out $T
python -I src/new/friday_candidates.py $T/friday_candidates.parquet
python -I src/new/check_rebuild.py $T             # per-file max |diff|, then every probe vector
```

## Probes and the features behind them

"Rebuilds exactly" was verified on 31 Oct 2026. The chain was rerun from the raw data into a scratch folder, and the
rebuilt files were compared with the saved ones. The `research/` scripts have no output argument, so they were run
with their file writes redirected to the scratch folder. Each probe vector was then rebuilt from the rebuilt file and
compared with `subs/<probe>_v.npy` and with the submitted values `subs/<probe>.npy`.

| Probe | Base | Feature (file : column) | Produced by | Rebuilds exactly |
|---|---|---|---|---|
| `q_m17_fire_civic` | m17_robust | `features/new/cand_unl_gap_civic.parquet : unl_gap_civic_cw` | `fire_extract` → `fire_sites` → `fire_screen` | yes (feature, vector and submission: diff 0) |
| `q_m17_fire_settle` | m17_robust | `features/new/cand_unl_gap_settle.parquet : unl_gap_settle_cw` | same | yes (0) |
| `q_m17_cbp_bq` | m17_robust | `features/new/cand_bq_k4.parquet : bq_k4_cw` | `cbp_candidates` | yes (0) |
| `q_m17_cbp_blg` | m17_robust | `features/new/cand_blg_c5_urbsp.parquet : blg_c5_urbsp_cw` | `cbp_candidates` | yes (0) |
| `q_m18_school_sites` | m18_step | `features/new/cand_school_sites.parquet : school_gap_cw` | `fire_extract` → `school_sites` | yes (0) |
| `q_m18_bnd_side30` | m18_step | `features/new/cand_bnd_T_side30_inc.parquet : T_side30_inc` | `boundary/sample2` → `boundary/screen_b` | yes (0; all four `samp2_<region>` files identical) |
| `q_m18_bnd_unsrural` | m18_step | `features/new/cand_bnd_T_uns_inc_rural.parquet : T_uns_inc_rural` | same | yes (0) |
| `q_m18_fire_bldfar` | m18_step | `features/new/cand_bld_far.parquet : bld_far_cw` | `fire_extract` → `fire_cand_all` → `fire_screen` | yes, to float precision: feature 3·10⁻¹⁶, vector 4·10⁻¹⁵, submitted values identical |
| `q_m18_c30fac0` | m18_step | `research/cbp/cand_cbp_c30_fac0.parquet : cbp_c30_fac0` | `research/cbp/final_cands.py --save` (from the feature table only) | yes (0) |
| `q_m18_cbpb` | m18_step | bundle of `research/cbp/cand_cbp_{office,osmci,empty}.parquet` (weights 0.0186 / 0.0149 / 0.0067) | `research/cbp/extract.py`, `extract_large.py` → `final_cands.py --save` → `research/bundles_m18.py` | yes (0) |
| `q_m18_roads` | m18_step | bundle of `research/friday_candidates.parquet : front, ob2, combo, hwyw, bcrun` (weights in `research/bundles_m18.py`) | `research/roads/` chain (see Order) → `friday_candidates` → `research/bundles_m18.py` | yes (0; all 32 columns of `research/roads/candidates.parquet` identical) |
| `q_m18_fireb` | m18_step | bundle of `research/friday_candidates.parquet : firehole, anchor` | `research/pois/` chain → `friday_candidates` → `research/bundles_m18.py` | yes for the submission: `anchor` exact, `firehole` within 1.5·10⁻⁹ (Gaps), vector 2·10⁻⁷, submitted values identical |
| `q_m18_rucc` | m18_step | strata `rucc_2023` (`gradprobe.covariates`) | `src/gradprobe.py custom m18_step rucc` | yes (0) |
| `q_m18_d13` … `q_m18_d17` | m18_step | eigen-directions 13–17 of the m11_pocket span (directions from m12_blend) | `src/gradprobe.py probes m18_step 13 … --dirs-from m12_blend` | yes (0); in span, no new feature |

The friday columns map to the research tables as follows (max diff 0):

* `front` = `research/roads/candidates.parquet:dTd_front`;
* `ob2` = `dTd_ob2`;
* `combo` = `dT_combo`;
* `hwyw` = `dTd_hwyw`;
* `bcrun` = `T_bc_w30_L232` minus the feature table's `T_bc`;
* `firehole` = `research/pois/candidates.parquet:fire_hole_inc`;
* `anchor` = `fire_anchor_far`.

The other saved files in `features/new/` also rebuild exactly (diff 0):

* `fire_sites_all`;
* `cand_unl_gap`, `cand_unl_gap_town` and `cand_unl_gap_anchor`;
* `cand_bq_soft`;
* `cand_town_farlisted_f0`;
* `cand_bnd_T_uns_inc`, `cand_bnd_oneside_share` and `cand_bnd_out_far_flag`;
* `samp2_*`.

## Gaps, fixes and caveats

* **Machine-specific paths (fixed).** Six scripts pointed at folders on another machine and at a
  `reference/reference/<r>/` layout. They now use paths relative to the repository and the real layout,
  `data/reference/<region>/` and `data/strata/<region>/`. The scripts are `fire_extract`, `fire_sites`,
  `fire_screen`, `cbp_candidates`, `boundary/sample2` and `boundary/screen_b`.
* **`cbp_candidates.py` (rewritten).** It ran `exec()` on a scratch file that is not in the repository. It is now
  self-contained and rebuilds its three files exactly. The weight's factor 1.4 (no Overture fire, EMS or school
  place) is a hand-set constant whose rationale is not recorded. An earlier variant `cro_soft` needed a building-tag
  table (`bldg_comm`) that is lost; it was never saved or probed.
* **`cand_bnd_*` names (fixed).** `screen_b.py` now writes `cand_bnd_<k>.parquet`, the names the probe specs cite.
* **`cand_all.parquet` (reconstructed).** Its producer is lost. `fire_cand_all.py` rebuilds it from definitions
  recovered from the saved candidates.
  * `bld_dL_km`: matches all 1,105 unsaturated tracts to < 10⁻⁶.
  * `town_farlisted`: the 2 km cut reproduces all 66 flagged tracts with no extra one. The data fix the cut
    between 1.99 and 2.05 km.

  Both saved files, `cand_bld_far` and `cand_town_farlisted_f0`, rebuild (above).
* **Determinism.**
  * `fire_sites.py` combined the site types in a set's iteration order, which changes with Python's hash seed.
    Sites with all three types then moved by one unit in the last place. The script now uses a fixed order, which
    reproduces the saved file bit for bit.
  * DuckDB's grouped sums come back in no fixed row order. This leaves 3·10⁻¹⁶ in `bld_far` and ≤ 2·10⁻⁸ m² in
    the area sums of `research/cbp/ext_*` (their counts are exact).
  * The same happens to the building cells of `research/pois/firegeo.py`. A rebuilt cache holds the same rows in
    another order, so `bw_dkm` moves by 10⁻¹³. The logistic fit in `build_cands.py` amplifies this to
    1.5·10⁻⁹ in `fire_hole_inc`. From the saved cache, `fire_hole_inc` is exact.
  * None of these changes a submitted value.
* **Hand-set constants.** Nothing records how these were chosen, or how many variants went through the label-free
  screens:
  * the site probabilities (0.6, 0.4, 0.3);
  * the distances (2, 3 and 5 km);
  * the thresholds (10 places, 150 buildings, 300 grid buildings, 2,000 m²);
  * the multipliers ×4 and ×5, k_r and the spread 0.35.
* **Probe writers overwrite.** `probe_custom.py` and `src/gradprobe.py` rewrite their `subs/` files.
  `research/bundles_m18.py --write` skips a probe that exists. Use `check_rebuild.py` to verify, never to regenerate.
