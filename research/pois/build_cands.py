"""Build research/pois/candidates.parquet (GEOID + one column per candidate, C.F row order) and screen them."""
import sys; sys.path.insert(0, "research"); sys.path.insert(0, "research/pois"); sys.path.insert(0, "src")
import numpy as np, pandas as pd, duckdb, types
from sklearn.linear_model import LogisticRegression
from screen import ctx, screen
from evval import EvVal
import feats
from features import ref, to5070, REGIONS
from pois2 import FIRE_STRICT, FIRE_NOT, FIRE_CATS
C = ctx(); D = C.D; F = C.F
Gc = pd.read_parquet("research/pois/cache/geo_cat.parquet")
Ga = feats.geo_feats(*feats.sites("any"))          # holes w.r.t. every known station (category + evidence)
E = EvVal(C)
ev = ((D.f_mis + D.f_mis_alt + D.bf_fire) > 0).values
elig = (D.f_cat.values == 0) & ~ev & (F.water_only.values == 0)
w = np.where(D.s_cat.values > 0, 0.5, 1.0) / 2 / (2 + F["D_conc"].values)   # composite jump of a full fire gap
B = np.c_[np.log1p(D.pop_total.fillna(0)), np.log1p(D.aland_km2.fillna(0).clip(lower=0)), D.rural.fillna(0),
          pd.get_dummies(D.region).values.astype(float)]
def geo_mat(G, near):
    return np.column_stack([np.log1p(G.far3_n), (G.anc_any_far > 0) * 1.0, (G.anc_po_far > 0) * 1.0, (G.anc_th_far > 0) * 1.0,
                            np.log(G.bw_dkm + 0.1), (G.anc_th_n > 0) * 1.0, (G.anc_po_n > 0) * 1.0, np.log(near + 0.1),
                            (D.p_police > 0) * 1.0, np.log1p(G.far5_max)]).astype(float)
Zc = geo_mat(Gc, D.fire_near_km.values)
mu, sd = Zc[E.el].mean(0), Zc[E.el].std(0)
mf = LogisticRegression(max_iter=3000, C=10).fit(np.c_[B, (Zc - mu) / sd][E.el], E.y)
mb = LogisticRegression(max_iter=3000, C=10).fit(B[E.el], E.y)
# apply with distances to ALL known stations (evidence stations also cover their area)
near_any = np.minimum(D.fire_near_km.values, Ga.bw_dkm.values * 0 + D.fire_near_km.values)   # point distance kept (cat)
Za = geo_mat(Ga, near_any)
pf = mf.predict_proba(np.c_[B, (Za - mu) / sd])[:, 1]; pb = mb.predict_proba(B)[:, 1]
out = pd.DataFrame({"GEOID": F.GEOID.values})
out["fire_hole_inc"] = np.where(elig, w * (pf - pb), 0.0)
out["fire_anchor_far"] = np.where(elig & (Ga.anc_any_far.values > 0), w, 0.0)
out["fire_th_far"] = np.where(elig & (Ga.anc_th_far.values > 0), w, 0.0)
out["fire_far3_bldg"] = np.where(elig, w * np.log1p(Ga.far3_n.values) / np.log1p(Ga.far3_n.values).max(), 0.0)
out["fire_far_pop_noev"] = np.where(elig, F.fire_far_pop.values, 0.0)
# multi-station: more OSM fire_station / fire-named buildings than listed + misfiled stations (partial gap)
out["fire_bldg_x"] = F["fire_bldg_x"].values * w * 2 if "fire_bldg_x" in F else 0.0
# fire-strict names filed in categories OUTSIDE pois2's FIRE_CATS (not junk), tracts with no category / evidence
con = duckdb.connect(); con.sql("LOAD spatial")
JUNK = r"(restaurant|bar|cafe|shop|store|retail|food|pizza|cannabis|clothing|church|fireworks|firework)"
cnt = []
for r in REGIONS:
    tp = f"data/strata/{r}/{r}-census-tracts.parquet"
    cnt.append(con.sql(f"""WITH p AS (SELECT geometry::GEOMETRY g, coalesce(categories."primary",'') cat, lower(coalesce(names."primary",'')) nm
                         FROM '{ref(r,'overture-pois.parquet')}')
        SELECT t.GEOID, count(*) n FROM p JOIN (SELECT GEOID, geometry::GEOMETRY g4 FROM '{tp}') t ON ST_Intersects(p.g, t.g4)
        WHERE cat <> 'fire_department' AND cat NOT IN {FIRE_CATS} AND NOT regexp_matches(cat, '{JUNK}')
          AND regexp_matches(nm, '{FIRE_STRICT}') AND NOT regexp_matches(nm, '{FIRE_NOT}') GROUP BY 1""").df())
cnt = pd.concat(cnt).groupby("GEOID").n.sum()
nx = out.GEOID.map(cnt).fillna(0).values
out["fire_name_othcat"] = np.where((D.f_cat.values == 0) & ~ev & (nx > 0), w, 0.0)
# establishment half: tract with a post office but few Overture places (business addresses without listed places)
po = Gc.anc_po_n.values > 0
out["estab_po_sparse"] = np.where(po, (1 - D.p_n.fillna(0).values / 60.0).clip(0, 1), 0.0)
out.to_parquet("research/pois/candidates.parquet", index=False)
Xs = np.c_[C.X, np.log1p(D.pop_total.fillna(0)), np.log1p(D.aland_km2.fillna(0).clip(lower=0)), np.log1p(D.pop_dens.fillna(0))]
C2 = types.SimpleNamespace(**vars(C)); C2.X = Xs
rows = []
for c in out.columns[1:]:
    z = out[c].values.astype(float)
    # mechanism: invisible stations follow the evidenced ones' pattern, at c = 1 or 2 times their frequency
    if c == "fire_hole_inc":
        r1, r2 = z, 2 * z
    elif c.startswith("fire"):
        p_extra = np.where(z != 0, pf - pb, 0.0)       # same mechanism, incremental probability on the flagged set
        r1, r2 = w * p_extra, 2 * w * p_extra
    else:
        r1, r2 = 0.05 * z, 0.10 * z
    a = screen(C2, z, c, r1); b = screen(C2, z, c, r2)
    rows.append(dict(name=c, n=a["n_nonzero"], orth=a["orth_share"], m14_nz=a["m14_mean_nz"], gain_c1=a["gain_rmse"], gain_c2=b["gain_rmse"]))
print(pd.DataFrame(rows).to_string())
print("elig", elig[C.sc].sum(), "fire_name_othcat n", (out.fire_name_othcat[C.sc] > 0).sum())
