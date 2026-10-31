"""Refined candidates from the building-level table of large buildings (research/cbp/large_<region>.parquet).
Usage: python -I research/cbp/screen3.py [--save]
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base import *  # noqa

E = load_ext()
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
L = pd.concat([pd.read_parquet(ROOT / "research" / "cbp" / f"large_{r}.parquet")
               for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]])
L = L.drop_duplicates("id")
L["fl"] = np.maximum(1, L.num_floors.fillna((L.height / 3.5).round()).fillna(1))
res = L.subtype.eq("residential") | L["class"].isin(["apartments", "house", "residential", "dormitory", "terrace"])
ag = L.subtype.isin(["agricultural", "outbuilding"]) | L["class"].isin(["barn", "farm_auxiliary", "greenhouse", "cowshed", "stable", "silo"])
noncbp = L["class"].isin(["parking", "school", "church", "hospital", "prison", "grandstand", "stadium", "hangar", "storage_tank"]) \
    | L.subtype.isin(["religious", "education", "military", "civic"])
elong = L.compact > 35
L["big"] = (L.a >= 2000)
L["x2k"] = L.big & ~res & ~ag & ~elong & ~noncbp
L["fa_multi"] = np.where(~res & ~noncbp & (L.fl >= 3), L.a * L.fl, 0.0)
g = L.groupby("GEOID")
A = pd.DataFrame({"n2k_all": g.big.sum(), "n2k_x": g.x2k.sum(), "fa_multi": g.fa_multi.sum(),
                  "n2k_x_empty": g.apply(lambda d: int((d.x2k & (d.np == 0)).sum()))}).reindex(F.GEOID.values).fillna(0)
pn = E.n.values.astype(float)
us = urban | special
pop = D.pop_total.values.astype(float); hu = D.acs_housing_units.values.astype(float)
gq = (pop > 500) & (hu < 0.15 * pop)                      # institutional (prison / dorm / base) tracts
C = {}
C["blg_c5_rural"] = gap(pn, 5.0 * E.n_2k.values) * ~us                              # teammate's unprobed rural twin
C["blg_rural_x"] = gap(pn, 5.0 * A.n2k_x.values) * ~us * ~gq                         # same rule, no farm / elongated / GQ
C["blg_urb_x_new"] = gap(pn, 5.0 * A.n2k_x.values) * us * ~gq * (gap(pn, 5.0 * E.n_2k.values) == 0)
C["emp_x_all"] = gap(pn, 7.0 * A.n2k_x_empty.values) * ~gq
C["office_fa"] = gap(pn, np.maximum(A.fa_multi.values - 100.0 * hu, 0) / 1000.0)
C["office_fa_rural"] = C["office_fa"] * ~us
cwB = 1.0 / np.where(F.D_conc.values > 0, 3.0, 2.0)
rows = []
bqk = pd.read_parquet(ROOT / "features/new/cand_bq_k4.parquet").set_index("GEOID").reindex(F.GEOID.values).bq_k4_cw.values
blk = pd.read_parquet(ROOT / "features/new/cand_blg_c5_urbsp.parquet").set_index("GEOID").reindex(F.GEOID.values).blg_c5_urbsp_cw.values
rows += [report("CAL bq_k4", bqk), report("CAL blg_c5_urbsp", blk)]
for n, z in C.items():
    rr = report(n, z * cw)
    nzm = sc & (z > 0)
    rr.update(mean_nz=round(float(z[nzm].mean()), 3), reg="/".join(str(int(((F.region.values == r) & nzm).sum()))
              for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]))
    rows.append(rr)
print(pd.DataFrame(rows).to_string(index=False))
E2 = E.assign(**{k: v for k, v in C.items()}, **{c: A[c].values for c in A.columns}, y18=y18, ur=D.ur_class.values,
              pop=pop, hu=hu)
cols = ["GEOID", "region", "ur", "pop", "hu", "n", "bq", "b_n", "n_2k", "n2k_x", "n2k_x_empty", "fa_multi", "y18"]
for c in ["blg_rural_x", "office_fa"]:
    print(c); print(E2[sc].sort_values(c, ascending=False)[cols + [c]].head(10).to_string(index=False))
if "--save" in sys.argv:
    import pickle
    pickle.dump({"C": C, "A": A}, open(ROOT / "research" / "cbp" / "_screen3.pkl", "wb"))
