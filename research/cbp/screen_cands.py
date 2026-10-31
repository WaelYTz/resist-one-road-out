"""Screen establishment-half and building-half candidate families at base m18 (offline, no labels).
Usage: python -I research/cbp/screen_cands.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base import *  # noqa

E = load_ext()
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
pn = E["n"].values.astype(float)
bqk = pd.read_parquet(ROOT / "features/new/cand_bq_k4.parquet").set_index("GEOID").reindex(F.GEOID.values).bq_k4_cw.values
blk = pd.read_parquet(ROOT / "features/new/cand_blg_c5_urbsp.parquet").set_index("GEOID").reindex(F.GEOID.values).blg_c5_urbsp_cw.values
us = urban | special
rows = [report("CAL bq_k4", bqk), report("CAL blg_c5_urbsp", blk)]
C = {}
# --- establishment half: non-residential building stock vs places ---
C["blg_c5_rural"] = gap(pn, 5.0 * E.n_2k.values) * ~us
C["emp2k_c4"] = gap(pn, 4.0 * E.n_2k_empty.values)
C["emp2k_c4_rural"] = gap(pn, 4.0 * E.n_2k_empty.values) * ~us
C["emp1k_c3"] = gap(pn, 3.0 * E.n_1k_empty.values)
C["empfa_400"] = gap(pn, E.fa_1k_empty.values / 400.0)
ufa = (E.fa_1k - E.a_1k).values                           # floor area above the ground floor, large non-res buildings
C["ufa_300"] = gap(pn, ufa / 300.0)
C["ufa_500"] = gap(pn, ufa / 500.0)
C["fa1k_800"] = gap(pn, E.fa_1k.values / 800.0)
C["fa1k_1500"] = gap(pn, E.fa_1k.values / 1500.0)
C["tall_300"] = gap(pn, E.fa_tall.values / 300.0)
C["ci_c3"] = gap(pn, 3.0 * E.n_ci.values)
C["ind_c3"] = gap(pn, 3.0 * E.n_ind.values)
C["nr_fa_400"] = gap(pn, E.fa_nr.values / 400.0)
# --- establishment half: place-mix ---
C["b2b_k3"] = gap(pn, 3.0 * E.b2b.values)
C["msft_k3"] = gap(pn, 3.0 * E.msft.values)
C["nonmeta_k2"] = gap(pn, 2.0 * (pn - E.meta.values))
C["closed_k15"] = gap(pn, 15.0 * E.closed.values)
for n, z in C.items():
    rows.append(report(n, z * cw))
R = pd.DataFrame(rows)
print(R.to_string(index=False))
