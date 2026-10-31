"""OpenStreetMap check of the six slowest-clearance action-list pockets that 07_external_osm.py never sampled.

Same method as 07_external_osm.py (graph rebuilt as in 02_egress.py, one Overpass query per pocket, cached in
discovery/external/osm_raw/, unit-capacity max-flow on the public and the full OSM graph, classes a / b / c /
unresolved). The pockets are the slowest entries of out/consequences/top10_clearance.csv not yet checked in OSM:
Scottsdale, Conroe, Austin's Colony, Phoenix, Tucson and Leander (region, tract and single-link road as listed there).

OSM data (c) OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright).
Usage: python -I discovery/07b_osm_slow_pockets.py [--offline]
Output: discovery/out/osm_slow_pockets.csv
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

DISC = Path(__file__).resolve().parent
sys.path.insert(0, str(DISC))

import pandas as pd  # noqa: E402
import shapely  # noqa: E402

x = importlib.import_module("07_external_osm")
from common import OUT, con, load_tracts, region_outline  # noqa: E402

SLOW = [  # (label, region, tract, single-link road) from out/consequences/top10_clearance.csv
    ("Scottsdale", "maricopa-az", "04013216849", "North 105th Street"),
    ("Conroe", "south-central-tx", "48339690502", "Old Conroe Road"),
    ("Austin's Colony", "south-central-tx", "48453002216", "Austin's Colony Boulevard"),
    ("Phoenix", "maricopa-az", "04013116730", "West Chandler Boulevard"),
    ("Tucson", "maricopa-az", "04019004132", "South Kolb Road"),
    ("Leander", "south-central-tx", "48453035900", "Fulkes Road"),
]


def main():
    x.RAW.mkdir(parents=True, exist_ok=True)
    tm = pd.read_parquet(OUT / "tract_metrics_all.parquet")[["GEOID", "whp_q"]]
    regions = sorted({r for _, r, _, _ in SLOW})
    P = pd.concat([pd.read_parquet(OUT / f"{r}_pockets.parquet") for r in regions], ignore_index=True)
    P = P[(P.n_bldg >= 50) & ~P.exit_outside_region].merge(tm, on="GEOID", how="left")
    sel = []
    for label, region, geoid, road in SLOW:
        s = P[(P.region == region) & (P.GEOID == geoid) & (P.egress_road == road)]
        s = s.sort_values("n_bldg", ascending=False).head(1)
        assert len(s) == 1, (label, region, geoid, road)
        sel.append(s.assign(sample="slow_clearance", label=label))
    sel = pd.concat(sel, ignore_index=True)
    x.FETCH["attempts"], x.FETCH["tiles"] = 4, True
    x.FETCH["allow_download"] = "--offline" not in sys.argv
    rows = []
    for region in regions:
        c = con()
        tr, tg = load_tracts(region)
        region_poly, pieces = region_outline(tg)
        G = x.eg.build_graph(c, region, "roads", None, "d", region_poly, pieces)
        G["seg_tree"] = shapely.STRtree(G["geoms"])
        for r in sel[sel.region == region].itertuples():
            rows.append(x.run_one(r, G, region, c))
        del G
    D = pd.DataFrame(rows)
    D.to_csv(OUT / "osm_slow_pockets.csv", index=False)
    print(D[["label", "region", "pocket", "n_bldg", "egress_road", "osm_class", "osm_subclass", "flow_public",
             "flow_full", "note"]].to_string(index=False))


if __name__ == "__main__":
    main()
