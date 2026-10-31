"""Final CBP-half / building-half candidates at base m18: build, screen, cross-correlate, save.

Inputs: research/cbp/ext_<region>.parquet (extract.py), research/cbp/large_<region>.parquet (extract_large.py),
features/new/cand_bq_k4.parquet and cand_blg_c5_urbsp.parquet (calibration), subs/*_v.npy (measured directions).
Usage: python -I research/cbp/final_cands.py [--save]  ->  research/cbp/cand_<name>.parquet (GEOID, <name>)
Each saved column is the candidate in y units (gap estimate x component weight), 0 on unscored tracts.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base import *  # noqa

E = load_ext()
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
L = pd.concat([pd.read_parquet(ROOT / "research" / "cbp" / f"large_{r}.parquet")
               for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx", "eastern-wa"]]).drop_duplicates("id")
L["num_floors"] = L.num_floors.astype(float); L["height"] = L.height.astype(float)
cls, sub = L["class"].fillna(""), L.subtype.fillna("")
res = sub.eq("residential") | cls.isin(["apartments", "house", "residential", "dormitory", "terrace", "hotel"])
ag = sub.isin(["agricultural", "outbuilding"]) | cls.isin(["barn", "farm_auxiliary", "greenhouse", "cowshed", "stable", "silo", "farm"])
noncbp = cls.isin(["parking", "school", "church", "hospital", "prison", "grandstand", "stadium", "hangar", "storage_tank",
                   "university", "college", "government", "public", "civic", "library", "post_office", "fire_station",
                   "kindergarten", "roof", "carport"]) | sub.isin(["religious", "education", "military", "civic", "medical"])
bulk = cls.isin(["warehouse", "industrial", "manufacture", "factory"]) | sub.eq("industrial")
elong = L.compact > 35
multi = (L.num_floors.fillna(0) >= 4) | (L.num_floors.isna() & (L.height.fillna(0) >= 16))
L["office_eq"] = np.where(multi & ~res & ~noncbp & ~bulk & ~ag,
                          np.minimum(L.a * np.maximum(L.num_floors.fillna(L.height / 3.5), 1) / 600.0, 40.0), 0.0)
L["fa_office"] = np.where(L.office_eq > 0, L.a * np.maximum(L.num_floors.fillna(L.height / 3.5), 1), 0.0)
L["empty_x"] = (L.a >= 2000) & ~res & ~ag & ~elong & ~noncbp & (L.np == 0)
L["bq_office"] = (L.np_bq >= 1) & (L.np_cons == 0) & ~res & ~noncbp
g = L.groupby("GEOID")
A = pd.DataFrame({"office_eq": g.office_eq.sum(), "fa_office": g.fa_office.sum(), "empty_x": g.empty_x.sum(),
                  "bq_office": g.bq_office.sum()}).reindex(F.GEOID.values).fillna(0)
pn = E.n.values.astype(float)
us = urban | special
pop = D.pop_total.values.astype(float); hu = D.acs_housing_units.values.astype(float)
gq = (pop > 500) & (hu < 0.15 * pop)                       # institutional tracts (prisons, dorms, bases)
cwB = 1.0 / np.where(F.D_conc.values > 0, 3.0, 2.0)        # building component weight (always defined)

C, W = {}, {}
L["ci_x"] = (L.a >= 1000) & (sub.isin(["commercial", "industrial"]) | cls.isin(["office", "warehouse", "retail", "industrial",
            "commercial", "manufacture", "factory", "supermarket"])) & ~res & ~noncbp
A["ci_x"] = L.groupby("GEOID").ci_x.sum().reindex(F.GEOID.values).fillna(0).values


def tune(f, target=320, mask=None):
    """scale s so that gap(pn, s*f) is nonzero on ~target scored tracts (the calibration candidates' support)"""
    m = np.ones(len(pn), bool) if mask is None else mask
    lo, hi = 1e-4, 1e3
    for _ in range(60):
        s = np.sqrt(lo * hi)
        nz = int(((gap(pn, s * f) > 0) & sc & m).sum())
        lo, hi = (s, hi) if nz < target else (lo, s)
    return s


# 1. multi-tenant office stock: >= 4-floor non-residential, non-bulk, non-public buildings (establishment-equivalents
#    = floor / 600 m2, capped at 40 per building), scaled to ~320 tracts, institutional tracts excluded
s1 = tune(A.office_eq.values, mask=~gq)
C["cbp_office"] = gap(pn, s1 * A.office_eq.values) * ~gq; W["cbp_office"] = cw
# 2. large (>= 2000 m2) compact non-farm, non-public buildings with NO Overture place inside, ~320 tracts
s2 = tune(A.empty_x.values, mask=~gq)
C["cbp_empty"] = gap(pn, s2 * A.empty_x.values) * ~gq; W["cbp_empty"] = cw
# 3. OSM-tagged commercial / industrial / office / retail buildings >= 1000 m2 vs places, ~320 tracts
s3 = tune(A.ci_x.values, mask=~gq)
C["cbp_osmci"] = gap(pn, s3 * A.ci_x.values) * ~gq; W["cbp_osmci"] = cw
# 4. weight structure: very sparse tracts where the facility half is likely undefined (estab weight 1/D, not 1/2D)
C["cbp_c30_fac0"] = F.estab_c30.values * (F.fac_all0.values > 0); W["cbp_c30_fac0"] = cw
# 5. building half: large non-Microsoft polygons that a footprint model would split (1 per 1500 m2), sparse part
extra = np.maximum(E.a_2k_nms.values / 1500.0 - E.n_2k_nms.values, 0)
bh = extra / np.maximum(E.b_n.values + extra, 1)
C["bld_frag"] = np.where(bh > 0.05, bh, 0.0); W["bld_frag"] = cwB
# teammate's unprobed rural twin of blg (reference only: farm buildings dominate)
C["blg_c5_rural"] = gap(pn, 5.0 * E.n_2k.values) * ~us; W["blg_c5_rural"] = cw
print("scales: office %.4f  empty %.3f  osmci %.3f" % (s1, s2, s3))

bqk = pd.read_parquet(ROOT / "features/new/cand_bq_k4.parquet").set_index("GEOID").reindex(F.GEOID.values).bq_k4_cw.values
blk = pd.read_parquet(ROOT / "features/new/cand_blg_c5_urbsp.parquet").set_index("GEOID").reindex(F.GEOID.values).blg_c5_urbsp_cw.values
rows = [report("CAL bq_k4 (real z -2.16)", bqk), report("CAL blg_c5_urbsp (real z -3.59)", blk)]
V = {}
for n, z in C.items():
    zz = z * W[n]
    rr = report(n, zz)
    nzm = sc & (z > 0)
    rr.update(mean_nz=round(float(z[nzm].mean()), 3), reg="/".join(str(int(((F.region.values == r) & nzm).sum()))
              for r in ["eastern-ok", "maricopa-az", "northern-ca", "south-central-tx"]),
              urb=round(float(us[nzm].mean()), 2))
    rows.append(rr)
    V[n] = custom_vector(F, X, y18, np.where(sc, zz, 0.0))
R = pd.DataFrame(rows)
print(R.to_string(index=False))
names = list(V)
Nn = []
for n in names:
    x = V[n][keep]; b = np.linalg.lstsq(M, x, rcond=None)[0]; Nn.append(x - M @ b)
print("\ncorr of the parts new vs the 8 measured directions:")
print(pd.DataFrame(np.corrcoef(np.array(Nn)), index=names, columns=names).round(2).to_string())
E2 = E.assign(**{k: v for k, v in C.items()}, **{c: A[c].values for c in A.columns}, y18=y18, ur=D.ur_class.values,
              pop=pop, hu=hu)
cols = ["GEOID", "region", "ur", "pop", "hu", "n", "bq", "b_n", "n_2k", "office_eq", "empty_x", "ci_x", "y18"]
for c in ["cbp_office", "cbp_empty", "cbp_osmci"]:
    print(c); print(E2[sc].sort_values(c, ascending=False)[cols + [c]].head(8).to_string(index=False))
if "--save" in sys.argv:
    R.to_csv(ROOT / "research" / "cbp" / "screen_final.csv", index=False)
    for n, z in C.items():
        if n == "blg_c5_rural":
            continue                                   # the teammate's candidate, reference only
        pd.DataFrame({"GEOID": F.GEOID.values, n: np.where(sc, z * W[n], 0.0)}).to_parquet(
            ROOT / "research" / "cbp" / f"cand_{n}.parquet", index=False)
    print("saved")
