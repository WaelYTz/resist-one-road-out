"""Combine all screen CSVs into one ranked table (research/roads/ranking.csv)."""
from pathlib import Path
import pandas as pd
R = Path(__file__).resolve().parent
parts = [pd.read_csv(R / f) for f in ["screen_results.csv", "screen_variants.csv", "screen_variants2.csv"]]
T = pd.concat(parts, ignore_index=True).drop_duplicates("name", keep="last")
DEF = {
 "dTd_front": ("TX/AZ freeway frontage + service roads (named 'Frontage', 'Service Rd', or 'Interstate 35' etc. on non-freeway segments within 120 m of a signed motorway/trunk) added to R, defined tracts only", "TIGER files frontage roads as S1200", "low-med"),
 "dTd_all": ("hwyw + front_lo + cur + edge mirror added to R, defined tracts only", "union of the unsigned mechanisms", "low"),
 "dTd_ob2": ("signed km 30-80 m outside the tract added to R, defined tracts only", "boundary copies offset > 30 m (rural TIGER misalignment)", "low"),
 "dT_combo": ("cur (all) + hwyw (CA) + front_lo (TX), incl. newly defined; keeps undefined counts within official", "count-consistent unsigned S1200", "low-med"),
 "dTd_hwyw": ("'<Name> Highway' without number and without route added to R, defined tracts only", "county highways filed S1200", "low"),
 "dT_hwyw_ca": ("as hwyw, northern-ca only, incl. newly defined (CA undefined +7 -> -1)", "Butte/Sutter/Yuba county highways S1200", "low-med"),
 "dTd_front_lo": ("frontage roads Overture files tertiary or lower only", "as dTd_front, not in O", "low-med"),
 "dT_cur_tx": ("unsigned current designations (SH/US/Hwy N...), TX (undefined +10 -> -2)", "route relation missing in OSM", "med (but tiny)"),
 "dT_edge_rate": ("region outline km x interior boundary-highway rate x 1/2 added to R", "outline copy outside region is cut from data", "med (tiny)"),
 "dTd_edge": ("mirror of visible outline coverage x1.2 added to R", "same", "med (tiny)"),
}
T["definition"] = T["name"].map(lambda n: DEF.get(n, ("", "", ""))[0])
T["mechanism"] = T["name"].map(lambda n: DEF.get(n, ("", "", ""))[1])
T["confidence"] = T["name"].map(lambda n: DEF.get(n, ("", "", ""))[2])
T = T.sort_values("gain_rmse", na_position="last")
cols = ["name", "n_nonzero", "n_big", "orth_share", "m14_mean_nz", "sum_abs_z", "gain_rmse", "gain_rmse_half", "confidence", "definition", "mechanism"]
T[[c for c in cols if c in T]].to_csv(R / "ranking.csv", index=False)
print(T[[c for c in cols[:9] if c in T]].to_string(index=False))
