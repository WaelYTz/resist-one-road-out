# Coverage-gap estimation without the reference layers — methodology

Team **resist** (Zindi) · Bias Bounty Mapping Equity Challenge · Part I, entered for Best Documentation. Final
model: m19 (public RMSE 0.057590). All 100 scored submissions (19 models, 81 probes) are listed in Appendix A.

**Requirement map.** Best Documentation asks for the "clearest, most reproducible methodology writeup". Each
required item is answered here in one line; the detail is in the section named.

| Required item | Short answer | Detail |
|---|---|---|
| Data sources | Overture roads, places and buildings, tract polygons, the strata table and the sample submission, all from the challenge bucket (163 files, SHA-256 in `docs/DATA_MANIFEST.md`). No removed reference layer, and no column derived from one, is read | §2 |
| How each component was computed | The organiser's formula (§3) is kept. What each removed reference would contain is rebuilt from permitted data: transport from the route numbers Overture carries (§5); facilities from misfiled places, building classes and expected missed stations and schools; establishments from place counts; buildings as a regional constant, since Overture already contains the Microsoft footprints (§6). The gap features are weighted from leaderboard probe scores, never from labels (§7) | §3–§7; one tract end to end in §4 |
| Edge case: zero-population tracts | 26 scored tracts. No special rule: the score measures map coverage, not people, and no term divides by population | §8, first case |
| Edge case: water-dominated tracts | 43 scored tracts more than half water. No special rule: observed and reference lengths are clipped to the same polygon | §8, second case |
| Edge case: tracts with no Overture data | 2 open-water tracts with no road, building or place: predicted 1, since a component is defined there and Overture has nothing. A probe confirmed y = 1 on the public one | §8, third case |
| Alternative weightings applied, and why | (a) Component weights: the organiser's equal weights are kept, and calibration recovers them (transport about 0.3 against 1/3); Part II applies an egress component at weights 0.2, 1/4 and 1/3. (b) Estimator weights: least squares, shrinkage, blends, gradient steps and fits to all scores, each scored on the board, with the reason it was tried and kept or dropped | §7.2 |
| Reproduction | One command rebuilds the per-tract tables (35 min for 8 of its 9 steps); one per model rebuilds each submitted file with 0 differing rows; SHA-256 of every submission | §10, Appendix B |

## 1. Summary

The reference scores are built from four layers that were removed from the package: TIGER roads, Microsoft
footprints, USGS facility counts and CBP establishments. We do not rebuild those layers. We take the organiser's
published formula and estimate, from **permitted** data only, what each removed layer would contain:

* **Transport** (most of the variance). TIGER `S1100/S1200` roads are, almost one for one, the roads that carry an
  Interstate, US or State route number, which Overture keeps in its `routes` attribute. We rebuild the reference
  length per tract from those routes, count a highway on a tract boundary in both neighbouring tracts, and count a
  stretch shared by several routes once per route (§5).
* **Facilities and establishments.** The official count uses Overture's `categories.primary` only, so a fire
  station or school filed under another category, or none, is invisible to it. We find these from place names and
  building classes, model how many facilities the listings miss, and flag tracts with very few places (§6).
* **Permitted strata.** The rural flag and the wildfire-hazard and climate-vulnerability percentiles enter as
  features (§6).
* **Calibration without labels.** Every weight is set from the public scores of our own low-amplitude probe
  submissions (§7).

Public RMSE: 0.070348 (m01) → 0.059617 (m04) → 0.058646 (m09) → 0.058143 (m14) → 0.057854 (m17, a teammate's
calibration of the same features) → 0.057615 (m18) → **0.057590 (m19, the final model)**. For each of the four
gradient-step models (m13, m14, m18, m19) the public score predicted before submission was within 0.000003 of the
actual one.

The pipeline (Python, DuckDB-spatial) rebuilds every per-tract table from the public bucket and reads no removed
layer and no column derived from one (§2). A from-scratch rebuild matched the stored tables, and every model m01–m19
rebuilds from them with 0 rows different; §10 says exactly what was checked.

![Pipeline (`docs/fig_diagrams.py`). Boxes in blue use the public leaderboard; all others read the challenge files only.](figs/diagram_pipeline.png)

### Glossary

| Term | Meaning |
|---|---|
| TIGER `S1100` / `S1200` | Census road classes (MTFCC): primary roads (limited access) and secondary roads (main arteries, usually with a route number). Together they are the removed transport reference |
| CBP; USGS NSD | County Business Patterns (establishment counts); USGS National Structures Dataset (fire / EMS / school counts): removed references of the POI component |
| O, R, R̂, x | observed Overture length in the tract, true reference length (unknown), our reconstruction of it, and x = O / R̂ |
| hinge | `max(0, 1 − x / s)`: a gap-shaped feature that falls from 1 at x = 0 to 0 at x = s; `_m15` means s = 1.5, `_h05` s = 0.5 |
| probe | a submission `p = s·f`: a feature f times a small amplitude s. Its score gives the public average of f·y (§7) |
| public average | the mean over the public 30% of scored tracts (about 2,814 of 9,379), written mean_Pub(·) |
| S0 | the public mean of y², 0.107246², read from the all-zero submission's public score |
| gradient probe | a submission `ŷ + 0.001·v` at a model ŷ; its score tells whether moving the predictions along `v` lowers the public error, and by how much (§7, P3) |
| direction d_k | a combination of the 28 features along which the fit error on the public subset is expected to be largest (d1–d17, P3). A step along it corrects a fit error and is not shrunk; a direction outside the features (e.g. `log_density`, fire sites) also fits public noise and is shrunk |
| E1, E3, LINE | a teammate's averaged fits of all probed features to every earlier score (§7.4); LINE is the direction from m16 towards E3 |
| disparity ratio | scorecard indicator: mean predicted gap in the flagged tracts ÷ mean in the other tracts |

**Model terms in plain words** (full list with definitions, code and probe IDs: Appendix A2a)

| Code name | Plain words |
|---|---|
| `r_<region>` | region level (one constant per region) |
| `T_conc` | road gap against signed routes, a stretch counted once per route on shared stretches |
| `T_ctyte_m15`, `_h05` | the same road gap with the reference stretched ×1.5 or shrunk ×0.5 (shape of partial gaps); `ctyte` adds the Eastern Oklahoma county routes that OSM tags `tertiary` or above |
| `T_bc` | road gap against the boundary-coverage reference (a highway on the tract edge counts once per route) |
| `T_name` | road gap against a reference that also counts local street names on signed roads |
| `T_sigob` | our first road gap: signed routes plus the 1–30 m band outside the tract |
| `D_conc` | the tract has a reference road (transport defined: 3 components instead of 2) |
| `T_m04_<region>`, `T_m04_rural` | m04's whole road-gap term, rescaled in one region or in rural tracts |
| `only_name`, `two_of3`, `all3_50` | only the street-name reference sees a road gap / exactly two of the three references do / all three do (gap above 0.5) |
| `school0`, `fire_gap1b`, `fire_ev_gap` | no Overture school listed; a fire station named or built in the tract but filed elsewhere (strict / evidence share) |
| `fac_struct`, `estab_c30` | expected facility gap from missed schools and stations (§6); very few places at all |
| `pocket_share` | share of the tract's buildings in single-egress pockets (Part II, the Bias Discovery entry) |
| `rural`, `whp_rank`, `cvi_rank` | rural flag; wildfire-hazard and climate-vulnerability percentiles (permitted strata) |

**A worked probe.** Submitting the constant 0.05 everywhere scored 0.089560921. With S0 = 0.107246²,
`mean_Pub(y) = (S0 − 0.089560921² + 0.05²) / (2 · 0.05) = 0.0598055`, the public mean gap. The same formula applied
to `p = s·f` gives the public average of f·y for any feature, and §7 turns those averages into weights.

## 2. Data

| Used (region `<r>`) | File, in `reference/<r>/` or `strata/<r>/` | What for |
|---|---|---|
| Overture roads | `<r>-overture-roads.parquet` | observed and reconstructed reference highway length |
| Overture places | `<r>-overture-pois.parquet` | facility counts, misfiled-facility evidence, place counts |
| Overture buildings | `<r>-overture-buildings.parquet` | building class / name evidence (fire station, school) |
| Census ACS housing | `<r>-census-acs-housing.parquet` | housing units: one establishment guess (`estab_hu03`, in the m15–m17 fits) |
| Sample submission | `<r>-sample-submission.csv` | scored tract list (GEOID read as text) |
| Tract polygons | `<r>-census-tracts.parquet` (strata) | clipping, boundary bands, area and water share |
| Strata table | `<r>-strata-tract-table.parquet` (strata) | urban/rural class, wildfire-hazard potential, climate-vulnerability index; population and land area (facility rates, m14's directions); from m15 on also tribal flag, SVI and summer heat days |

All files come from the challenge bucket (`reference/` and `strata/`; two download commands in Appendix B §1; 163
files, 4.60 GB, SHA-256 of each in `docs/DATA_MANIFEST.md`). `run_all.py` also tabulates Overture rail,
infrastructure and unfiltered roads, which no model term uses. **Other information used, no data files:** the
challenge page's formula and published summary numbers (undefined shares, length ratios, component counts; §3,
§5.4, §8); the all-zero public score posted in the forum (S0, §7.1); the TIGER/Line technical documentation, text
only (§5.3); and the public scores of our own submissions (Appendix A).

**Never read.** The TIGER, Microsoft-footprint, HIFLD/USGS facility and CBP files, and any coverage-gap file. In
`src/features.py`, `ref()` refuses any path whose name contains a removed layer. **Strata columns excluded on
purpose**, because they are derived from building footprints or housing-unit counts and their status was never
ruled on: `usfs_BuildingCount_sum`, `usfs_BuildingCover_mean`, `usfs_BuildingDensity_mean`, `usfs_HUCount_sum`,
`usfs_HUDen_mean`, `carbonplan_buildings`. All lengths are computed in EPSG:5070
(`ST_Transform(..., 'EPSG:4326', 'EPSG:5070', always_xy := true)`), the projection of the reference computation.

## 3. Target structure (from the challenge page)

For each component, `gap = 1 − min(1, observed / reference)`; the component is undefined when `reference = 0`. The
tract score is the mean of the defined components:

* **T, transport.** Overture length of class `motorway|trunk|primary|secondary` against TIGER `S1100+S1200`
  length, both clipped to the tract.
* **B, building.** Overture building count against the Microsoft footprint count.
* **P, POI.** The mean of two halves. The facility half is the mean of the defined fire, EMS and school gaps
  (Overture `categories.primary` counts against USGS counts). The establishment half compares all Overture places
  with CBP establishments.

B and P are defined in virtually every tract. Writing `d = 1[T defined]`, this gives

    y = (B+P)/2 − d·(B+P)/6 + d·T/3

so transport enters with weight 1/3, and only where a reference highway exists; elsewhere B and P each weigh 1/2.

## 4. The final model

| `ŷ = clip( Σ_j w_j·f_j + Σ_k c_k·v_k , 0, 1 )`  and  ŷ = 1 on the two open-water tracts |
|---|

In plain words, for every tract:

* **f_j** are the per-tract features of §5–6: road gaps against rebuilt references, facility and establishment
  gaps, region indicators and permitted strata. Each is computed from Overture and the strata table alone.
* **w_j** are global weights, the same in every tract. They solve one linear system built from the public averages
  that the probes return (§7). No tract label enters.
* **v_k** are directions (one number per tract) along which a gradient probe measured whether the public error
  falls when the predictions move. **c_k** is the step that minimises the measured error. Each v_k has
  root-mean-square about 1 over the scored tracts, so c_k is the typical size of the change it makes.
* **clip** keeps predictions in [0, 1]; since y ≥ 0, clipping at 0 can only lower the error. The two tracts with no
  Overture data at all are set to 1 (§8).

**How the final model m19 is built.** Each line is a frozen JSON spec in `subs/` that `src/make_submission.py`
rebuilds exactly; every stage is clipped to [0, 1] and sets the two open-water tracts to 1.

| Model | Exact definition | Public RMSE |
|---|---|---|
| m09, m11 | clip(Σ_j w_j·f_j) on 27 and 28 features, w solved from the probe averages (§7.1) | 0.058646, 0.058760 |
| m12 | 0.6773·m09 + 0.3227·m11 | 0.058609 |
| m13, m14 | m12 + Σ c_k·v_k along 4, then 9 more measured directions (below) | 0.058277, 0.058143 |
| m15 | 0.7·m14 + 0.3·E1, E1 = the mean of 6 regularised fits to all 79 usable scores (a teammate's, §7.4) | 0.057955 |
| m16 | m14 + 2·(m15 − m14), the public optimum on that line | 0.057884 |
| m17 | 0.7·m16 + 0.3·E3, E3 = the same kind of fit to 81 scores, with one prior scale per family of terms | 0.057854 |
| m18 | m17 + Σ c_k·v_k along 8 directions measured at m14, m16 and m17 (a teammate's) | 0.057615 |
| **m19** | m18 + Σ c_k·v_k along 5 more combinations of the features (d13–d17), measured at m18 | **0.057590** |

**m14** (public 0.058143), the core of every later model, has the boxed form with 28 features and 13 directions. Its
28 weights are those of the blend m12 = 0.677·m09 + 0.323·m11 written as one linear model (exact except in the
307 / 446 scored tracts where m09 / m11 were clipped at 0):

| Region level | w | Transport | w | Transport (cont.) | w | Facilities, other | w |
|---|---|---|---|---|---|---|---|
| `r_eastern-ok` | −0.015 | `T_conc` | −0.110 | `two_of3` | −0.040 | `fac_struct` | +0.346 |
| `r_maricopa-az` | −0.017 | `T_ctyte_m15` | +0.093 | `T_m04_eastern-ok` | +0.220 | `school0` | +0.024 |
| `r_northern-ca` | +0.003 | `T_bc` | +0.155 | `T_m04_maricopa-az` | −0.127 | `school0_south-central-tx` | −0.015 |
| `r_south-central-tx` | −0.011 | `T_name` | +0.160 | `T_m04_rural` | −0.288 | `fire_gap1b` | +0.040 |
| **Strata** | | `D_conc` | +0.003 | | | `fire_ev_gap` | +0.006 |
| `rural` | +0.017 | `T_sigob` | +0.052 | | | `estab_c30` | +0.031 |
| `rural_eastern-ok` | +0.032 | `T_ctyte_h05` | −0.089 | | | `pocket_share` | +0.018 |
| `whp_rank` | +0.012 | `only_name` | +0.012 | | | | |
| `cvi_rank` | +0.016 | `all3_50` | +0.019 | | | | |

Read together, the road terms form one curve in x (§5.5, figure there). `T_m04_<region>` and `T_m04_rural` add
0.220, −0.127 and −0.288 times m04's whole road-gap curve in Eastern Oklahoma, in Maricopa and in rural tracts: road
gaps count more in Eastern Oklahoma and less in Maricopa and in rural tracts. The region levels are small because
the features carry the level.

m13 then adds steps along d1–d4, c = (−0.00104, +0.00114, −0.00562, +0.00224), and m14 along d5–d9,
c = (−0.00070, −0.00102, +0.00152, −0.00001, +0.00123). The directions d1–d9 are combinations of the 28 features,
chosen where the fit error is expected to be largest (§7, P3). m14 also steps along four directions that are **not**
combinations of the 28 features. Each is computed per tract, made independent of the 28 features by least squares
over the scored tracts, set to 0 on open water and scaled to root-mean-square 1 (`src/gradprobe.py`, `covariates()`):

| Direction | Per-tract definition before that projection | Why | c_k |
|---|---|---|---|
| `divisor_nonT` | (1 − `D_conc`) × the non-transport part of m13 | where no highway reference exists the composite averages 2 components, not 3, so non-transport gaps weigh 1/2 instead of 1/3 | +0.00123 |
| `log_density` | log10(1 + population / land km²), land floored at 0.01 km² | urban density, not otherwise in the model | −0.00121 |
| `log_pop` | log10(1 + population) | tract size | −0.00080 |
| `cal_yhat2` | ŷ² of m13 | bends the calibration at large predictions | −0.00033 |

These four coefficients are shrunk by k = 0.55 against public-sample noise (§7, P3). All 13 steps together move the
predictions by 0.0069 root-mean-square (m14 against m12). Appendix A2b lists every weight in every fitted model, A2c
every step coefficient.

**After m14** (§7.4). m15–m17 replace part of m14 by the average of several global fits of all probed features (51
with the region indicators), the four m14 directions and the earlier models' predictions, fitted at once to the
scores of all earlier submissions. m18 and m19 add steps along directions whose gradients were measured at several
models. m19's five directions d13–d17 are further combinations of the 28 features, measured at m18 on 30–31 Oct;
like every in-feature step they are not shrunk: c = (−0.00147, −0.00002, −0.00035, +0.00050, +0.00077). Three
directions outside the features, measured at m18 at the same time (a bundle of road-reference variants, a bundle of
establishment-count variants, and school sites), showed no signal (z = −0.09, −0.21, +0.20): their family's shrinkage
factor is 0, so m19 does not use them. Each averaged fit is clipped separately, so m19 is a weighted average of
clipped sums of the boxed form, not a single one.

**One tract, end to end.** Tract `40069660202` (Census Tract 6602.02, Johnston County, Eastern Oklahoma): rural,
1,631 residents, 578 km² of land, 60 Overture places. Features from `feature_table()` in `src/probes.py`, weights from
`subs/m12_blend.json`, predictions from `subs/*.csv`.

| Part | What the challenge files show | Features f_j | Σ w_j·f_j |
|---|---|---|---|
| Transport | Overture has 60.5 km of the four scored road classes. The rebuilt reference R̂ is 93.0 km: 92.1 km of signed routes inside, counted once per route, and 0.9 km in the boundary bands. So x = O / R̂ = 0.651 | `T_conc` 0.349, `T_ctyte_m15` 0.566, `T_bc` 0.346, `T_name` 0.361, `T_sigob` 0.009, `D_conc` 1, `T_m04_eastern-ok` = `T_m04_rural` = 0.123 | +0.120 |
| Facilities, establishments | no place filed as a fire station or a school; "Reagan Volunteer Fire Department" is listed twice, both under `fire_protection_service`; 60 places in all | `fire_gap1b` 1, `fire_ev_gap` 1, `school0` 1, `fac_struct` 0.167, `estab_c30` 0, `pocket_share` 0 | +0.128 |
| Strata, region | rural; wildfire-hazard rank 0.80; climate-vulnerability rank 0.75; Eastern Oklahoma | `rural` 1, `rural_eastern-ok` 1, `whp_rank` 0.803, `cvi_rank` 0.749, `r_eastern-ok` 1 | +0.071 − 0.015 |
| Linear model | the sum over the 28 weighted terms (weights: the m14 table above) | | **0.305** = m12 |
| Later stages | m13 0.290 · m14 0.285 · m15 0.282 · m16 0.280 · m17 0.279 · m18 0.282 | | **m19: 0.277** |

If R̂ were the true reference, the transport gap would be 1 − 0.651 = 0.349, worth 0.349 / 3 = 0.116 of the score;
the road terms give 0.120. The facility half is a full gap if the fire type is defined, and strict evidence says a
station exists: `fac_struct` = 1/2 × 1/3 = 0.167 is its whole share of the score, of which the fit keeps about a third
(weight 0.346). The steps then lower this tract from 0.305 to 0.277.

## 5. Transport

### 5.1 Which Overture roads stand in for TIGER S1100/S1200
`src/routes2.py` classifies each Overture segment by the networks in `routes[]`:

| class | networks | in reference? |
|---|---|---|
| SIG | `US:I…`, `US:US…`, `US:<ST>`, `US:<ST>:(Loop\|Spur\|Business\|Toll\|Beltway\|Bypass\|Alternate\|Truck\|Express…)`, toll authorities | yes |
| HIST | Historic / Old / Scenic / Future / NHT / NHS-only | no |
| FM | `US:TX:(FM\|RM\|PR\|RE)` (Farm/Ranch-to-Market) | no |
| CTY | `US:<ST>:<County>`, `US:CA:CR`, `US:BIA` | no (tested, §9) |

Our first version filed state Loop, Spur and Toll networks under "business". That dropped Phoenix Loops 101/202/303
and San Antonio Loops 410/1604; fixing it was the single largest correction.

### 5.2 Boundary effect and boundary coverage
Clipping uses closed polygons, so a reference highway digitised exactly on a tract boundary is counted in **both**
neighbouring tracts, while its Overture copy, a few metres to one side, counts in **one**. The other tract then has
a reference highway with no observed counterpart: a genuine scored gap that looks like an artefact (panels a–b). `src/bands.py` and `src/routes4.py` measure signed-route length 0–1 m
outside the tract (`oo`), 1–30 m outside (`ob`) and, as a control, 30–80 m outside (`ob2`). Signed length is 5×
larger in the 1–30 m band than in the control (Eastern Oklahoma: 2.3 vs 0.46 km per tract), about 8.6× per metre of
band width, so these are boundary roads, not parallel streets. The reconstructed reference is `in + oo + ob`.

![Panel (a): a real tract enclosed by signed highways that run just outside its boundary. (b) and (c): schematics of the two counting rules (`docs/fig_diagrams.py`).](figs/diagram_schematics.png)

The 1–30 m band has a flaw on divided highways: the tract boundary follows one carriageway, so the band also picks
up the *other* one (59–75% of signed km in that band is one-way, against 31–52% inside tracts). `src/bcov.py`
therefore measures the length of the tract **boundary** that runs within 15 m of a signed road, keeping only
connected pieces longer than 60 m (which drops roads that merely cross the boundary) and counting each stretch once
per concurrent route, however many carriageways lie beside it. The interior part is the signed km more than 15 m
inside. Both references enter the model (§5.5).

### 5.3 Concurrent routes and local names
Where several route numbers share one roadway, the reference length counts once per route (panel c). We weight
each signed segment by its number of distinct `(network, ref)` pairs among real route systems; overlay networks
(NHS, STRAHNET, Texas Trunk System) are not counted. The km-weighted multiplicity is OK 1.30, AZ 1.09, CA 1.06 and
TX 1.13. This follows the TIGER/Line file structure: the 2024 technical documentation (§4.12.4) says the road files
"contain multiple overlapping road segments", one per feature name on the same edge
(https://www2.census.gov/geo/pdfs/maps-data/data/tiger/tgrshp2024/TGRSHP2024_TechDoc.pdf; we read only the
documentation, never the data). With concurrency, the road-gap probe's weight is 0.292 (close to 1/3) and the
predicted public RMSE falls from 0.0786 to 0.0714.

Local street names on signed highways (15–26% of signed km) would duplicate the same way. Counting them on every
signed edge pushes the OK length ratio to about 0.62, below the published minimum, so the ratio check alone rejects a
full local-name reference. The leaderboard disagrees in part: `T_name` (`src/routes5.py`, one extra copy where the
segment's primary name is a street name, not a route designation) takes weight 0.153 in m03 next to the route-only
estimates and cut the predicted RMSE by 0.0011. The model blends both references; a plausible reading is that the
reference carries the local-name copy on part of the network only.

### 5.4 Plausibility checks (`src/diag_ref.py`)
The challenge page publishes two numbers we can check without any label:

| reference hypothesis | share of tracts undefined (published .21/.55/.37/.28) | Overture ÷ reference length (published 0.71–1.59) |
|---|---|---|
| signed + boundary bands | .221 / .537 / .381 / .286 | 1.03 / 1.60 / 1.58 / **1.87** |
| + concurrency | .221 / .537 / .381 / .286 | **0.74 / 1.39 / 1.34 / 1.49** |
| + all OK county routes | .215 (OK) | 0.44 (OK, below range) |
| + Texas FM roads | .177 (TX, far off) | — |

Order: OK / AZ / CA / TX. These checks only rule hypotheses in or out; no number here is a fitting target.

### 5.5 The estimate: a calibrated curve in x = O / R̂
The organiser's gap is `max(0, 1 − O/R)` with R the true reference length. Our R̂ is a reconstruction, so the
expected true gap is a smooth, decreasing function of `x = O / R̂`. We approximate it with a few hinges, each probed
once: `T_conc` (hinge at x = 1, R̂ = signed routes × concurrency + boundary bands), `T_ctyte_m15` (hinge at 1.5 on
the same reference plus the OK tertiary county routes, §9: partial gaps where Overture has up to 1.5× the
reconstruction), `T_bc` (hinge at 1, boundary-coverage reference), `T_name` (hinge at 1, local-name reference) and
`D_conc = 1[R̂ > 50 m]`, which carries the composite's switch from 2 to 3 components where a reference road exists.
In m04 the weights are −0.152, +0.101, +0.171, +0.168 and −0.001. The negative `T_conc` weight bends the curve:
large estimated gaps are slightly overstated and partial gaps understated, which is what an uncertain reference
predicts. The 1.5 hinge cut the predicted public RMSE from 0.0700 to 0.0665; a further hinge at x = 2 gained nothing
(0.06524 → 0.06520), so the curve ends near x = 1.5. Later models add a hinge at 0.5 (`T_ctyte_h05`), the first
estimate (`T_sigob`), agreement indicators between the three references and the regional / rural rescalings (§4).

![The transport term of m04, drawn on a common x as if all references coincided (`docs/fig_curve.py m04_whp_rural_fire`). Next to the exact gap at weight 1/3 (dashed) it is flatter near x = 0 and keeps a partial gap up to x ≈ 1.5: our reconstruction is sometimes shorter than the true reference.](figs/gap_curve.png)

## 6. Facilities, establishments and buildings

**Finding misfiled facilities** (`src/pois2.py`). For each type we count Overture places in the official category;
places whose *name* says the facility exists while the place is filed under a plausible wrong category ("Volunteer
Fire Department" under `community_services_non_profits`, "Elementary School" under `education`; exclusion lists
remove extinguisher companies, Firehouse Subs, preschools, driving schools and similar); and buildings of class
`fire_station` / `school`. Overture is sparse here: the EMS category exists in only 4–9% of tracts, and 22–33% of
tracts have an Overture fire station but no EMS record.

**Fire and school terms.** `fire_gap1b` = 1 where Overture lists no fire station but strict evidence shows one
(a misfiled named place or a `fire_station` building); `fire_ev_gap` is the evidence share
`misfiled / (category + misfiled)`, or 1 where no station is listed but any evidence exists. Added in m03,
`fire_ev_gap` was that model's largest single gain (predicted RMSE 0.06415 → 0.06175). `school0` = 1 where Overture lists no school. The
bare absence indicators (no fire station; a fire station but no EMS) took weights near 0: the signal lies where
evidence shows a station that the category count misses, not in absence alone.

**The expected facility gap, `fac_struct`** (`src/probes.py`, from m06). The official facility half is the mean of
the gaps of the *defined* facility types, and a type is defined when the reference holds at least one facility. We
model the reference count as the listed facilities plus a Poisson number M of missed ones:

* *Schools.* M_s ~ Poisson(λ_s), λ_s = 0.2 · population / 2,700 (about one K-12 school per 2,700 residents, 20% of
  them unlisted). With o_real non-junk school places and o_all all school-category places (junk names included, as
  in the official count), the gap given M = m is `clip(1 − o_all / (o_real + m), 0, 1)`.
* *Fire stations.* M_f ~ Poisson(λ_f), λ_f = 0.3 · (land km² / 150 + population / 25,000); the gap given M = m is
  `1 − f / (f + m)` with f listed stations. Where strict evidence of an unlisted station exists (`fire_gap1b`'s
  rule), M is conditioned on M ≥ 1.
* *Definedness.* A type is defined for sure when Overture lists it (school: a non-junk school place; fire: a
  station or strict evidence of one), otherwise with
  probability π = 1 − e^(−λ). With g_s, g_f the expected gaps given that the type is defined, the expected facility
  half is `π_s(1−π_f)·g_s + π_f(1−π_s)·g_f + π_s·π_f·(g_s+g_f)/2`. EMS is left out (its probes gave nothing).
* *Composite weight.* `fac_struct` = that value / 2 / (2 + `D_conc`): the facility half is half of P, and the tract
  score divides by 2 or 3 defined components.

If the assumed rates were right, its weight would be 1; the fit gives 0.346 (m12 fit), so the missed-facility rates
or the shape are only partly right. A variant with the expected count calibrated on Overture itself (the mean
listed count in the tract's region × size-decile bin, area deciles for fire and population deciles for schools, with
listing probabilities 0.7 for fire stations and 0.85 for schools, i.e. expected missed = 0.3/0.7 and 0.15/0.85 ×
the bin mean; `fire_eg2`, `school_eg2`) was built but never probed.

**Establishments.** `estab_c30 = max(0, 1 − places / 30)`, where places counts every Overture place in the tract
(the observed side of the establishment half). It is positive only in the 466 scored tracts with fewer than 30
places, where the establishment gap is most likely large; weight +0.031 (m12 fit). A proxy that guessed the CBP
count as 0.03 × ACS housing units (`estab_hu03`) gained 0.00002, and `1 − places / 100` was not kept either.
**Buildings** stay a regional constant: Overture already ingests Microsoft footprints, so the building gap is small.

**Strata.** `rural` (strata urban/rural class) and `whp_rank` (percentile rank of the tract-mean USFS
wildfire-hazard potential) each cut the predicted RMSE by about 0.0003 (m04; weights 0.015 and 0.019);
`cvi_rank` (climate-vulnerability percentile) followed in m05, and m15–m17's fits also use the probed `tribal`,
`svi_rank` and `heat_rank`. None measures coverage. They carry the part of the
gap that rises with rurality and hazard beyond what the map-based terms capture (§7.3).

## 7. Calibration: how the scores set the weights

**How the leaderboard is used, in five lines.**
1. Each submission returns one number: its RMSE over the public 30% of the scored tracts.
2. Expanding the square, the score of a probe `p = s·f` (a feature times a small amplitude) gives one public
   average, mean_Pub(f·y), where y is the hidden score.
3. The weights that minimise the public error solve one linear system in those averages: 28 probe scores fix
   m14's 28 weights, and 13 gradient-probe scores fix its 13 step coefficients.
4. A probe never reveals a tract's score. It averages over about 2,814 tracts, so each weight carries sampling noise
   of the public subset, which an entry rule and shrinkage keep small (P2, P3).
5. We submitted 81 probes and 19 models; Appendix A lists every one with its score and what it measured.

### 7.1 The calibration steps
For a submission `p` and the unknown public subset Pub, `S(p) = RMSE² = mean_Pub(p²) − 2·mean_Pub(p·y) + mean_Pub(y²)`:
each score is one linear equation in the unknown labels.

1. **Anchor.** The all-zero public score posted in the forum gives `S0 = mean_Pub(y²) = 0.107246²`; our constant
   probe reproduces it.
2. **Probes.** `p = s·f` (maximum 0.02) returns `mean_Pub(f·y) = (S0 − S(p) + mean(p²)) / (2s)`, with `mean(p²)`
   over all scored tracts.
3. **Weights.** `w = G⁻¹b`, with b the public averages and G = mean(f_i·f_j) the matrix of feature products over all
   scored tracts, which needs no labels. Predicted public RMSE: `sqrt(S0 − 2w·b + w·G·w)`.
4. **Budget.** 28 weights: 4 region constants (eastern-wa, which is not on the public board, borrows northern-ca's)
   and 24 structural estimates. From m06 on, a term enters only if it cuts the predicted RMSE by at least 0.0003
   (0.0001 for terms covering most tracts); m05's four weak terms had delivered less than predicted.
5. **Gradient steps** (m13, m14). The fit uses G over all tracts, the score the public tracts' own products; this
   *public-subset mismatch* is the largest part of the weight error. A gradient probe `ŷ + 0.001·v` measures the public
   gradient along v, and the step to the minimum of the measured quadratic removes the mismatch along v. Steps along
   directions that are not combinations of the features also fit public noise, so they are shrunk (P3).

Appendix P0 gives every model's predicted and actual score, P1–P3 the details (offsets, open water, shrinkage,
gradient probes); Appendix A2 every probed feature, its public average and its weight in every model.

### 7.2 Alternative weightings, and why

We read this rubric item in two ways.

**(a) The composite's own component weights.** The tract score weighs its defined components equally: transport
1/3 where a reference highway exists, B and P 1/3 each there and 1/2 each elsewhere (§3). This is the organiser's
formula, not our choice, so the model keeps it. Calibration recovered it without being told: the fitted
transport weight was 0.320 for our first road-gap estimate and 0.287–0.301 in each model from m01 to m04, against
the theoretical 1/3. Tracts are weighted equally, as in the RMSE that is scored; population- or area-weighted fits, of
tracts or of components, were not tested, because they would optimise a different quantity from the one the
leaderboard measures and would make the probe averages inconsistent with the score. The one term taken from
Part II, `pocket_share`, counts buildings rather than residents (Part II allocates residents by building share, and its
hazard ratio is the same with buildings, 3.10×); no residents-weighted term was probed.

**An alternative composite, applied (Part II §4.12c).** The score cannot see whether residents depend on a single
road link, so the Bias Discovery entry adds a fourth component, `egress_gap` (the share of a tract's residents in
single-egress pockets), with m14's prediction S standing in for today's score: composite = (1 − w)·S + w·egress_gap.
At w = 0.2, 1/4 and 1/3 it replaces 204, 277 and 406 of the 977 tracts in the pooled worst decile; at 1/4 the
decile's share of pocket residents rises from 10.6% to 25.4% while its share of all residents stays at 8.6–8.9%
(`python -I discovery/21_egress_component.py`, checked by `discovery/verify_findings.py`). Why three weights: an
equal-weight mean of k defined components gives w = 1/(k + 1), so 1/4 where all three are defined and 1/3 where two
are; 0.2 is a down-weighted sensitivity.

**(b) The estimator's weights**, i.e. how the global weights w_j and steps c_k are set:

| Weighting rule | Why we tried it | Public RMSE | Outcome |
|---|---|---|---|
| Least squares `w = G⁻¹b`, 27 terms (m09) | the fit from the probe averages itself | 0.058646 | base of every later model |
| The same 27 weights shrunk toward 0 by their noise, empirical Bayes (m10) | in simulation, shrinkage helped the private 70% in 71–98% of splits | 0.058904 | lost to m09: most weight error is the public-subset mismatch, which shrinkage does not remove (P2) |
| Least squares with the pocket term, 28 terms (m11) | its probe cut the predicted RMSE from 0.05648 to 0.05614 | 0.058760 | worse than m09 |
| Blend 0.677 × m09 + 0.323 × m11 (m12) | the mix that minimises the public score predicted from the two files' scores | 0.058609 | better than both; base of the steps |
| Steps along 4 directions where the mismatch is largest (m13) | simulated private gain −0.00046 | 0.058277 | kept |
| 9 more directions; the 4 outside the features shrunk by k = 0.55 (m14) | simulated private gain −0.00079 / −0.00103 at 8 / 12 directions | 0.058143 | kept |
| A teammate's rules (§7.4): one regularised fit to all 79 usable scores (m15); the line search m14 → m15 (m16); one prior scale per family of terms (m17); a step over 8 directions measured at three models (m18) | every score is one linear equation in the weights, and §7.1 used only the feature probes; along a line the score is an exact quadratic; one common prior shrinks transport as hard as the weak families | 0.057955; 0.057884; 0.057854; 0.057615 | each kept; m15 delivered 68% of its predicted gain, m18 its predicted score to 0.0000016 |
| Step along 5 more in-feature directions at m18, unshrunk (m19); 3 directions outside the features dropped | in-feature steps correct a fit error that the private 70% shares (P3); the 3 outside directions measured no signal, so their shrinkage factor is 0 | 0.057590 | final model; predicted to 0.0000003 |

Two further rules were only simulated and never submitted: dropping the weak terms (−1 < t < 1) and refitting, and
shrinkage over all 45 probed features; both lost on the private board when m09's weights are the truth (+0.00022,
+0.00026; P2).

### 7.3 Reflection on the bias scorecard (models m03 and m04, as shown on the submissions page)

| Indicator | m03 | m04 | Indicator | m03 | m04 |
|---|---|---|---|---|---|
| Rural vs urban | 1.96× | 2.31× | Winter drought | 1.25× | 1.29× |
| Tribal vs non-tribal | 2.63× | 2.69× | Summer drought | 0.95× | 0.97× |
| High social vulnerability | 1.16× | 1.13× | Summer heat | 0.60× | 0.58× |
| High climate vulnerability | 1.32× | 1.33× | High hazard + high vulnerability | 1.13× | 1.12× |
| Wildfire hazard | 1.40× | 1.65× | | | |

**We used the scorecard as a diagnostic.** Next to the leading entries' public scorecards (rural about 2.2×,
wildfire about 1.6×), m03's ratios were low, which suggested our estimate was too flat along those two axes. Probes
of the rural flag and the wildfire-hazard percentile confirmed it: each cut the predicted RMSE, m04 lowered the
public RMSE, and its two ratios rose to 2.31× and 1.65×. The scorecard chose which features to test, never their
size. The ratios describe our estimate, not the truth. The tribal ratio is largely geographic: most tribal tracts
lie in Eastern Oklahoma, the region with the highest public mean gap (region probes: about 0.127, against
0.042–0.068 elsewhere). Summer heat at 0.58× is a metro effect: Phoenix and San Antonio have the most heat and the
most complete Overture coverage. The scorecard cannot see whether the mapped roads connect (Part II).

### 7.4 From m14 to the final model

m15–m18 were built by a teammate on the same features, probes and frozen-spec format, and m19 applies the same
step code at m18. m14 used the feature probes for its weights and the gradient probes for its steps, separately;
m15–m19 use every score at once, in three ways. Each is a frozen spec that `make_submission.py` rebuilds without
refitting (Appendix B §4).

* **One fit to every score (m15, m17).** Every submitted file p_j (model, feature probe or gradient probe) gives one
  linear equation in the global weights, `mean_Pub(p_j·y) ≈ Σ_k mean(p_j·x_k)·w_k`. E1 solves the 79 usable equations
  logged up to m14 (the open-water probe dropped) for 55 terms (the 51 probed features with the region levels, and
  m14's four directions) plus 10 terms for the parts of m01–m14 that clipping puts outside those features. It is a
  regularised least-squares fit: each equation is weighted by the sampling error of the public 30%, and a common
  prior scale τ (by maximum marginal likelihood, 0.0105–0.0107) keeps weak, correlated terms small. Six variants
  (three residual-variance shapes × two clipping priors) are averaged, and m15 = 0.7·m14 + 0.3·E1. E3 refits with
  81 scores and one prior scale per family of terms (transport 0.0085–0.0093; facility, strata, establishment and
  directions 0.0042–0.0049), so the strong transport terms are not shrunk as hard as the weak ones; m17 =
  0.7·m16 + 0.3·E3. The share 0.3 was fixed in advance to bound the change from a scored base (rms 0.0025 for m15,
  0.0008 for m17).
* **An exact line search (m16).** On the line p(t) = A + t·d between two submitted files A and B = A + d, the public
  score is exactly `S(t) = (1 − t)·S_A + t·S_B + (t² − t)·h` with h = mean_Pub(d²), which needs no labels (taken over
  all tracts). For d = m15 − m14 the optimum is t = 2.19, capped at 2: m16 = m14 + 2·(m15 − m14). Its score puts the
  public curvature at 1.049·h, so m16 sits at the optimum of that line.
* **A step over gradients measured at several models (m18).** m18 combines, at m17, gradients measured at m14
  (d10–d12, combinations of the features), at m16 (the line from m16 towards E3, from two model scores) and at m17
  (four new directions, below). A gradient measured at another model is carried over with the all-tract average of
  `v·(ŷ − ŷ_k)`; for d10–d12 the carried-over part is as large as the gradient itself. The step is the same as P3's,
  and directions outside the features are shrunk per family (k = 0.46 for the line, 0.71 for fire, 0.84 for
  establishments). Predicted public RMSE 0.057613 (−0.000241 against m17); rms change 0.0042; no tract clipped.
* **m19, the final model** (31 Oct), steps at m18 along five more in-feature directions, d13–d17 (probes 9VSCBaA6,
  aiEUyX2r, NWXaPEUm, HvqgvEky, oB2Tmpqh; measured gradients +0.001330, +0.000014, +0.000342, −0.000450,
  −0.000735). In-feature steps are not shrunk (P3): c = (−0.001469, −0.000018, −0.000346, +0.000497, +0.000773).
  Predicted public RMSE 0.0575899, actual 0.0575896 (UxWKw4mX). The three directions outside the features measured
  at m18 at the same time showed no signal (§4), so m19 leaves them out.

**New per-tract estimates behind m18's directions** (`src/new/`, probed at m17). Where Overture has nothing at all,
§6's evidence terms cannot see a missing station. *Fire sites* are towns (an address locality with ≥ 10 places),
civic anchors (post office, town or city hall, courthouse, library or police place) and settlements (≥ 150
buildings in connected 250 m cells) with no fire evidence within 3 km (5 km for anchors). Each site holds an
unlisted station with a probability set by hand (0.6 / 0.4 / 0.3), and `fire_civic` (towns and anchors) and
`fire_settle` (settlements) are the resulting expected fire gaps at their composite weight. For the *establishment
half*, `cbp_bq = max(0, 1 − places / (4 × places from the BrightQuery business registry inside Overture))` and
`cbp_blg = max(0, 1 − places / (5 × buildings over 2,000 m²))` in urban or special-use tracts. All four gradients
came back negative, as these features predict (z = −2.82, −1.36, −2.16, −3.59): the reference has gaps where they put
them, at 15–32% of the size the hand-set rules imply. `fire_settle` is not significant on its own.

**Predicted against actual** (P0): m15 delivered 68% of its predicted gain (0.057868 predicted, 0.057955 actual);
m16's prediction, built from measured scores, was close to exact (0.057878 against 0.057884); m17 0.057864–0.057871
against 0.057854. The two step models built from measured scores only were exact: m18 0.0576131 against 0.0576147,
m19 0.0575899 against 0.0575896. **Not known:** the private effect of m15–m19. The line direction was itself fitted
to public scores, so its shrinkage factor 0.46 may be too generous; this is untested, and it is why m17 is our
second final pick (§11).

### 7.5 What transfers to a region without a leaderboard

The reference reconstructions (signed routes with boundary bands and concurrency, §5; misfiled-facility evidence
and expected missed facilities, §6) and the official formula need only Overture, tract polygons and the strata table,
so they transfer to any region as they are. The weights do not all transfer. The transport weights recovered the
composite's 1/3, so a version with theory weights (transport hinges summing to 1/3 where defined, `fac_struct` at
weight 1) is a reasonable untested starting point. The region levels, the regional and rural rescalings and the
strata weights are measured on these four regions' public tracts and would need a new calibration: a few hundred
labelled tracts, or a leaderboard. The gradient steps and the m15–m19 layers correct the fit to this leaderboard's
public subset and do not transfer at all.

## 8. Edge cases

### The three named cases

Counts are over the 9,379 scored tracts. Each case gives its definition, the rule we apply, why, and the mean
prediction of m14 / m17 / m19 for those tracts (`subs/*.csv`; over all scored tracts 0.0595 / 0.0584 / 0.0585).

* **Zero-population tracts: 26.** *Definition:* `pop_total` = 0 in the strata table (TX 14, Maricopa 11, Eastern
  OK 1); 2 of them are the open-water tracts below. *Rule:* **no special rule.** *Why:* the gap measures map
  coverage, not people: 24 of the 26 have Overture roads, buildings and places, and no term divides by population
  (m14's population directions use `log10(1 + pop)`). Of the 28 terms only `fac_struct` uses population, as the rate
  of expected schools and fire stations: with no residents and no listed school, the school type counts as
  undefined. `ur_class` is missing in exactly these 26, so `rural` = 0. *Mean prediction:* 0.1665 / 0.1702 /
  0.1756; without the 2 open-water tracts 0.0971 / 0.1010 / 0.1070.
* **Water-dominated tracts: 43.** *Definition:* water share `1 − ALAND / polygon area` (EPSG:5070) above 0.5 (TX
  40, northern CA 2, Eastern OK 1; median share 0.65); 2 of them are open water. *Rule:* **no special rule**,
  unless the tract has no Overture data (next case). *Why:* observed and reference are clipped to the same polygon,
  so water needs no correction. Land area only scales the expected fire stations in `fac_struct` and enters m14's
  density direction, floored at 0.01 km². *Mean prediction:* 0.1350 / 0.1337 / 0.1340; without the 2 open-water
  tracts 0.0928 / 0.0915 / 0.0917.
* **Tracts with no Overture data: 2.** *Definition:* no Overture road segment, building or place (`48039990000`,
  `48057990000`: open water, `ALAND` = 0, population 0). *Rule:* **predict 1** (`water_only`, from m02); every
  step direction is 0 there, so later models keep the 1. *Why:* the published component counts (6,324 + 3,028 +
  27) cover all 9,379 scored tracts, so a component is defined there, and Overture has nothing, so that gap is 1.
  Probe `p_water_only` found one of the two in the public subset, with y = 1 (P1). *Mean prediction:* 1 in all
  three models.

### Other edge cases

| case | count (scored) | handling |
|---|---|---|
| no reference highway (transport undefined) | 3,028 published (3,059 in our reconstruction) | road gap 0; the switch from 3 to 2 components is carried by `D_conc` (§5.5) |
| no Overture places of a facility type | 13–20% have none of the three | absence indicators; the type's definedness in `fac_struct` (§6) |
| eastern-wa (not on the public board) | 415 | same model; region constant borrowed from northern-ca |
| zero km of the four scored road classes in Overture | 137 | the observed length is 0, so the road gap is 1 wherever R̂ > 0, otherwise undefined |
| missing strata values (`ur_class` 26, `svi_overall` 85, `usfs_WHP_mean` 0) | — | `rural` = 0 where `ur_class` is missing; a missing WHP, SVI or climate value takes the median rank 0.5 (SVI enters only from m15 on, as `svi_rank`) |
| GEOID with a leading zero (Maricopa 1,592; northern-ca 591) | 2,183 | GEOID read and written as text everywhere |

## 9. Alternatives tried and dropped (reference definitions)
* **Texas FM roads in the reference.** Rejected: the TX undefined share would fall to 0.18 against the published 0.28.
* **County routes in the reference.** Rejected for CA and TX, where the undefined counts break. In OK, all county
  routes push the length ratio to 0.44, below the published range, and the probe split the OK transport weight
  0.113 / 0.178 between the reference without and with them, so only part of them are in the reference. County
  routes that OSM tags `tertiary` give OK a ratio of 0.706, matching the published minimum of 0.71; that variant is
  the OK reference behind `T_ctyte_m15` and `T_bc`.
* **Fire station present but EMS absent** (USGS files fire and EMS stations as one class, 74026; ambulance services
  are 74001). Weight ≈ 0, re-tested with a plain "no Overture fire station" indicator: both ≈ 0 (−0.005, −0.007).
* **Uniform reference multiplier ×1.5** instead of concurrency: superseded; concurrency explains the level, and a
  1.5 hinge on top of it captures the partial gaps.
* **Broad name-match facility evidence**: replaced by strict patterns after false hits (Firehouse Subs, preschools,
  driving schools).

## 10. Reproduce
```bash
python run_all.py                     # 9 steps -> 45 per-tract tables in features/ (35 min for 8 of the 9)
python src/make_submission.py subs/m19_step.json --check subs/m19_step.csv        # final model: 0 rows differ
python src/fit.py r_eastern-ok r_maricopa-az r_northern-ca r_south-central-tx T_conc T_ctyte_m15 T_bc \
  D_conc school0 T_name fire_ev_gap whp_rank fire_gap1b rural --no-water-fix   # m04's 14 weights
```

Data download, setup, every command, runtimes and the SHA-256 of every model: Appendix B. Models m11 and later also
need `discovery/out/tract_metrics_all.parquet` (Part II scripts 01–03). **What was checked, exactly.** A run of
`run_all.py --out features_check` (14 Oct) rebuilt from the raw data the 8 table steps that existed then (40 tables,
35.2 minutes); every table matched the stored one (largest difference 7.7·10⁻⁹, from DuckDB's parallel summation),
and m02, m03 and m04 rebuilt from those tables are byte-identical to the submitted files. The ninth step, `fire3`,
was added later and was not part of that run. Every model m01–m19 was then rebuilt from the stored tables: 0 rows
differ for all, and the files are byte-identical except m15–m17, written on another system with LF line endings
(equal values, other SHA-256).

## 11. Limitations
* There is no accuracy claim beyond the public leaderboard; the private 70% decides the ranking.
* **Public-subset fit.** The public averages are exact for the public 30%, but the private 70% has its own, so
  weights fitted to them lose some accuracy there. The entry rule, the 28-term budget and the shrinkage of steps
  outside the features limit the loss. Our two final picks are **m19** (UxWKw4mX), which carries every measured
  direction, and **m17** (45zyMpgC), a hedge in case m18's steps outside the features (fire sites, establishment
  candidates, the line to E3) fitted public-board noise. m18 is no hedge: it differs from m19 only by in-feature
  steps, which correct a fit error and hold on the private board too.
* **Probe precision.** A probe's `mean(p²)` is taken over all scored tracts instead of the unknown public subset; at
  amplitude 0.02 this shifts an implied weight by under 0.01 (simulated). eastern-wa has no probe of its own.
* **Steps outside the features** fit public sampling noise as well as signal. We shrink them (P3), but their private
  gain is expected to be smaller than their public gain. The realized gradients came out smaller than the prior
  expected (0.2–1.5 prior standard deviations).
* **Shared blind spot.** A highway whose OSM route relation is missing is absent from both our reference and our
  observed length (in TX about 6,000 of 116,000 named-highway km have no route). The facility evidence uses English
  regular expressions.

## Part I appendix — calibration details

### P0. Every model: predicted against actual public score

| Model | Date | Weights | Added (plain words) | Predicted | Actual public | Offset |
|---|---|---|---|---|---|---|
| m01 | 13 Oct | 7 | region levels, route-based road gap, Oklahoma county routes, no school listed | 0.07000 | 0.070348 | +0.0003 |
| m02 | 14 Oct | 9 | partial road gaps (hinge at 1.5), boundary-coverage reference, transport-defined flag; open water → 1 | 0.06524 | 0.063472 | −0.0018 |
| m03 | 15 Oct | 11 | local-name road reference, misfiled fire stations | 0.06175 | 0.060198 | −0.0016 |
| m04 | 16 Oct | 14 | strict fire-station evidence, rural flag, wildfire-hazard rank | 0.06102 | 0.059617 | −0.0014 |
| m05 | 18 Oct | 21 | Oklahoma and rural road-gap scales, climate-vulnerability rank, agreement of the road references (3 terms), two more road hinges | 0.06007 | 0.059234 | −0.0008 |
| m06 | 19 Oct | 23 | expected facility gap (`fac_struct`), very sparse establishments | 0.05956 | 0.059230 | −0.0003 |
| m07 | 20 Oct | 24 | Maricopa road-gap scale; refit without the public open-water tract (P1) | 0.05685* | 0.058927 | +0.0021* |
| m08 | 21 Oct | 26 | two of the three road references agree on a gap; no school listed, Texas scale | 0.05660* | 0.058785 | +0.0022* |
| m09 | 22 Oct | 27 | rural scale for Eastern Oklahoma | 0.05648* | 0.058646 | +0.0022* |
| m10 | 23 Oct | 27 | m09's terms, weights shrunk by empirical Bayes (P2) | 0.05701* | 0.058904 | +0.0019* |
| m11 | 23 Oct | 28 | share of buildings in single-egress pockets (Part II) | 0.05614* | 0.058760 | +0.0026* |
| m12 | 24 Oct | 28 | blend 0.677 · m09 + 0.323 · m11 of the two submitted files | 0.05629* | 0.058609 | +0.0023* |
| m13 | 25 Oct | 28 | m12 plus a step along 4 measured directions (P3) | **0.058278** | **0.058277** | **−0.000001** |
| m14 | 27 Oct | 28 | m13 plus a step along 9 more measured directions, 4 of them outside the features (P3) | **0.058146** | **0.058143** | **−0.000003** |
| m15 | 28 Oct | 55 | a teammate's fit to all 79 usable scores, blended 0.3 into m14 (§7.4) | 0.057868 | 0.057955 | +0.000087 |
| m16 | 28 Oct | 55 | public optimum of the line m14 → m15 (step 2) | 0.057878 | 0.057884 | +0.000006 |
| m17 | 29 Oct | 55 | one prior scale per family of terms, blended 0.3 into m16 | 0.057864–0.057871 | 0.057854 | −0.000010 to −0.000017 |
| m18 | 30 Oct | 55 | step at m17 along the line to E3, d10–d12, two fire-site and two establishment directions | **0.0576131** | **0.0576147** | **+0.0000016** |
| m19 | 31 Oct | 55 | m18 plus a step along 5 more in-feature directions, d13–d17 (final model) | **0.0575899** | **0.0575896** | **−0.0000003** |

**Reading.** From m02 to m04 the actual score beats the prediction by 0.0014–0.0018: the open-water rule (§8) is
invisible to the formula. m05's weak terms delivered less than predicted, which set the entry rule (§7.1). From m07
on (*) the public open-water tract is left out of the fit, and the remaining +0.002 is the public-subset mismatch
(P3), common to every model, so model differences are what the prediction gets right. For the four gradient-step
models (m13, m14, m18, m19) the prediction is exact to 0.000003, because it uses measured scores only. m15's and m17's predictions are the teammate's posterior estimates stored in their
specs; m16's is the exact quadratic along the line m14 → m15 with the curvature taken over all scored tracts.
"Weights" for m15–m19 counts the terms of the averaged fits: 51 probed features with the region levels, and m14's
4 directions (§7.4). Appendix A's model rows list the terms each model adds.

### P1. Offsets between predicted and actual scores, and the open-water measurement
m01's small positive offset comes from clipping and from approximating the public subset's `mean(p²)` by the
full-set mean. From m02 on, the actual score beats the prediction by 0.0014–0.0018: m02 set the two open-water
tracts to 1 (§8), which the formula cannot see (about 0.0025 of public RMSE per such tract in the public subset).
m05's seven new terms delivered about 0.0004 of the 0.0010 predicted; four had predicted gains below 0.0001 with
large opposite-sign weights, the signature of fitting noise; hence the entry rule.

**Open water, measured.** A probe equal to 0.02 on the two open-water tracts only scored 0.107180671, so
`k/n_Pub = (S0 − S)/(2·0.02 − 0.02²)` gives k = 0.995: exactly one of them (y = 1) is public. That tract entered
every probe average through the probe's value there (for `estab_c30`, which is 1 on a tract with no places, it was
23% of the average). From m07 on, `fit.py` removes it: averages over the other public tracts, G over the non-water
tracts, and S0 without its y² (the model predicts it exactly). This is why Appendix A2a's averages are lower than
Appendix A's by 0.000355 times the feature's mean on the two open-water tracts (const 0.05945 against 0.0598055).
Under this rule m05 and m06 would have been predicted at 0.05726 and 0.05702. The remaining +0.0020 is the public
subset's own `mean(p²)`, which sits above the all-tract mean; it is common to every model (m06 → m07: predicted
−0.00017, actual −0.0003). Differences between two models still carry about ±0.00025 of public-subset noise.

### P2. Fitting for the private board: shrinkage (m10)
The weights carry the sampling noise of the public 30%. The averages `b̂` have covariance
`V = 0.7/n_Pub · (mean(x x′ y²) − b b′)` (0.7, the private share, is a finite-population correction: public and
private tracts make up the whole set; `y²` comes from the fit plus its residual variance, scaled with the predicted
level), so `ŵ = G⁻¹b̂` has covariance `G⁻¹VG⁻¹`. For m09 this noise costs about
1.9·10⁻⁴ of private MSE (about +0.0017 RMSE), and 20 of its 27 weights have |t| < 2, mostly collinear road terms in
large opposite-sign pairs (`T_conc` −0.11 against `T_bc` +0.15). m10 keeps m09's terms and replaces the weights by
the empirical-Bayes posterior mean (`fit.py --eb`): prior `w_j ~ N(0, τ²/var(x_j))` for every term except the region
constants, τ = 0.0089 by maximum marginal likelihood of `b̂`. The opposite-sign pairs shrink most (`T_conc` → 0.000,
`T_m04_rural` −0.29 → −0.09); the strong terms barely move (`fac_struct` 0.349 → 0.333).

**Checked by simulation** (300 random 30/70 splits; synthetic targets with the same features and noise level; every
rule fitted from the simulated public 30% only):

| Rule | Private RMSE vs least squares, if m09's weights are the truth | ... if the shrunken weights are | Public RMSE vs least squares |
|---|---|---|---|
| Shrinkage on m09's 27 terms (m10) | −0.00023 (better in 71% of splits) | −0.00057 (98%) | −0.00015 / −0.00041 |
| Drop the weak terms (−1 < t < 1), refit | +0.00022 (23%) | +0.00013 (36%) | +0.00022 / +0.00016 |
| Shrinkage on all 45 probed features | +0.00026 (31%) | −0.00070 (94%) | +0.00014 / −0.00069 |

The same simulation predicts the least-squares offset (+0.0025, sd 0.0028, against +0.0022 observed for m09). The
prediction formula cannot credit shrinkage (it predicts m10 at 0.05701; the simulation expected about 0.0584).
**On the board m10 lost** (0.058904 against 0.058646): most of the weight error is not the kind that shrinkage
removes (P3).

### P3. Gradient probes (m13 on; `src/gradprobe.py`)
The public score is `S(w) = w′G_Pub w − 2w′b_Pub + S0`, with `G_Pub` the matrix of feature products over the public
tracts, but the fit solves `G w = b_Pub` with the all-tract `G`. Since `b_Pub = G_Pub w* + noise`, the error splits as
`w − w* = G⁻¹(G_Pub − G) w* + G⁻¹·noise`. In simulation the first part, the public-subset mismatch, is 80% of the
weight error (about +0.0013 RMSE on the public board *and* the private one): the constant +0.002 offset in P0. It can
be measured directly. A submission `ŷ + εv` scores
`S(ŷ + εv) = S(ŷ) + 2ε·mean_Pub(v·(ŷ − y)) + ε²·mean_Pub(v²)`, so one submission returns the public gradient along
v (at ε = 0.001 the quadratic term is known to 10⁻⁹). The in-feature directions `v_k = X d_k` are the generalized
eigenvectors of `(V_G, G)`, with `V_G = 0.7/n_Pub · Cov(x·ŷ)` the expected spread of the mismatch over random 30%
subsets: they rank the combinations of features by how much mismatch they are expected to hold. Where the base
predicts below 0.02, v may only push up, so a probe is never clipped. After K measured gradients m, the step
`ŷ + Σ c_k v_k` with `c = −H⁻¹m` (`H_kl` = mean of `v_k v_l`) is the minimum of the measured quadratic, i.e. the
public least-squares point inside the measured directions (a Newton step).

* **Does it help the private board?** In 400 simulated 30/70 splits, the step along the top 4 / 8 / 12 / 28
  directions changes private RMSE by −0.00046 / −0.00079 / −0.00103 / −0.00128 and beats the base in 86% / 96% /
  98% / 99% of splits, because the mismatch is an error of the *fit*, not a property of the public tracts.
* **Checked on the board.** m13 (predicted 0.058278, scored 0.058277) was the first exact prediction, since the
  formula no longer needs the all-tract `mean(p²)`; m14 followed (0.058146, 0.058143).
* **Directions outside the features** (functions of strata columns or of the model's own output) measure new signal
  μ plus public sampling noise n of about 0.001 per unit direction (σ, from the residual variance scaled with the
  predicted level). Public and private tracts make up the whole set, so the private gradient is `μ − (0.3/0.7)·n`: a
  step on the noise helps the public 30% and hurts the private 70%. With a common prior `μ ~ N(0, τ²)` over these
  directions, the private-optimal coefficient is `k·c` with `k = (τ² − 0.43σ²)/(τ² + σ²)`, and `τ²/σ² = mean(z²) − 1`
  is estimated from all of them (`z = m/σ`); for m14 k = 0.55. In simulation this common rule beats shrinking each
  direction on its own |m|. In-feature directions are not shrunk.

`make_submission.py` rebuilds a step model from its frozen spec: base model, directions and coefficients, and the
saved vector of each direction outside the features.
