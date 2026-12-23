# One road out: who lives behind a single road link, and what an escape-route map leaves out

<p>
  <img alt="top language" src="https://img.shields.io/github/languages/top/WaelYTz/resist-one-road-out?style=flat-square">
  <img alt="last commit" src="https://img.shields.io/github/last-commit/WaelYTz/resist-one-road-out?style=flat-square">
  <img alt="repo size" src="https://img.shields.io/github/repo-size/WaelYTz/resist-one-road-out?style=flat-square">
</p>


In five US regions, **2.88 million people (7.1%)** live in places that hang on the road network by one link. If a fire
or a crash blocks it, the map shows no other way to drive out. The challenge data has a road layer made for escape
routes. For 17.5% of the people in such places where wildfire hazard is highest, that layer drops a second connection
that exists on the full map. Many of those are service roads or tracks, and some are private, so nobody can tell from
the layer whether they could be used.

![Left: more people live behind one link where wildfire hazard is highest. Middle: the escape-route filter hides the second exit, most of all there. Right: the check against current OpenStreetMap.](discovery/figs/summary_three_claims.png)

Made by team **resist** for the Zindi **Bias Bounty Mapping Equity Challenge** (2026) and entered for its Best Bias
Discovery and Best Documentation prizes. The repository holds the full code, the cached outside checks and all outputs.

- [`discovery/FINDINGS.md`](discovery/FINDINGS.md) is the full technical report on the bias.
- [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) documents the leaderboard model. A teammate built its versions m15 to
  m18 (§7.4).

The five regions are eastern Oklahoma, eastern Washington, south-central Texas, Maricopa County (Arizona) and northern
California.

## The finding

The challenge's own data README describes the scored `roads` layer as *"Escape-route framing; service/pedestrian
classes dropped."* In the network that layer defines, **2.88 million residents (7.1%) live in 13,775 pockets** (at least 50
buildings each) whose only connection to the rest of the network is one road link.

- **The escape-route filter hides exits.** For 17.5% (15.8–19.2%) of the pocket residents in the highest
  wildfire-hazard quartile, a second way out exists in Overture, but only in the classes the filter drops.
- **Concentrated where the hazard is highest.** Highest vs lowest wildfire-hazard quartile: 3.1x crude (county-block
  CI 2.35–4.63); 1.71x (1.23–2.52) at equal region, rural class and density; no gradient within rural tracts (0.96x).
- **Checked against two outside sources.** In current OpenStreetMap, 29 of 33 random high-hazard pockets have no
  public second road either, and 22 of 33 are strictly single-access. FHWA's public-road inventory (HPMS 2024, on
  the same OSM graph) gives an upper bound of 31 of 33. Of the ten slowest-clearance pockets, 9 have no public second
  road in OSM.
- **Who carries it.** Care homes are 4.9x as often behind one link in the highest-hazard quartile as in the lowest
  (4.7x, 1.7–11.7, at equal region and rural class; at equal density the interval includes 1);
  about 486,000 pocket residents are 65+; mobile-home parks sit in pockets 2.6x as often as buildings do.
- **What it does to the scorecard.** Adding egress as a fourth score component at weight 1/4 replaces 277 of the 977
  tracts in the worst decile. A five-line query on the hidden scores can test the claim (`FINDINGS.md` §4.12b).
- **What to do.** `discovery/out/action_list_full.csv` lists 5,095 high-hazard single-exit pockets county by county
  (about 825,000 residents in 195 counties). For California, this is the list SB 99 asks counties to produce.

## Check every headline number in seconds

```bash
pip install pandas pyarrow
python discovery/verify_findings.py      # recomputes 107 reported numbers from discovery/out: PASS 107/107
```

## Reproduce

Python 3.11 and the pinned packages in `requirements.txt`. The challenge data is public; place it under `data/` at
the repository root:

```bash
pip install -r requirements.txt awscli
aws s3 sync s3://us-west-2.opendata.source.coop/humane-intelligence/bias-bounty-mapping-equity-challenge/reference/ data/reference/ --no-sign-request
aws s3 sync s3://us-west-2.opendata.source.coop/humane-intelligence/bias-bounty-mapping-equity-challenge/strata/ data/strata/ --no-sign-request
```

Then run the scripts in the order given in `discovery/FINDINGS.md` §6, from the repository root. The OpenStreetMap,
ACS, HPMS and CAL FIRE checks rerun offline from the cached responses in `discovery/external/` (`--offline`).
Runtimes, seeds and parameters are in the same section, and §7 describes every output file.

## The leaderboard model (Part I)

Final private picks: **m19_step** (public RMSE 0.057590, Zindi ID UxWKw4mX) and **m17_robust** (0.057854,
45zyMpgC). `docs/METHODOLOGY.md` explains how each gap component is estimated and how edge cases are handled.
`docs/REPRODUCE.md` rebuilds every submission from the challenge data:

```bash
python run_all.py --out features_check        # 9 steps, 45 per-region tables (~35 min plus fire3)
BB_FEATURES_DIR=features_check python src/make_submission.py subs/m19_step.json --check subs/m19_step.csv
```

`subs/` holds the frozen spec, CSV and probe vector of every submission. `subs/log.csv` gives the public score of each.

## Data and licences

- **Challenge data** (Overture Maps extracts and strata tables): not included; downloaded as above. Outputs derived
  from Overture follow Overture's licences (ODbL for the transportation theme, CDLA-Permissive-2.0 for the others).
- **OpenStreetMap** (validation only): © OpenStreetMap contributors, available under the Open Database Licence
  (https://www.openstreetmap.org/copyright). Cached Overpass responses are in `discovery/external/osm_raw/`.
- **U.S. Census Bureau ACS** via Census Reporter, **FHWA HPMS 2024** and **USDA Forest Service** roads: U.S.
  Government works, public domain. **CAL FIRE damage inspections (DINS)**: listed on data.gov under CC-BY.
  **ADOT ATIS**: published "as is", used for a cross-check only. All cached in `discovery/external/`.
- No removed reference layer (TIGER roads, Microsoft buildings, HIFLD, CBP) is used anywhere.
