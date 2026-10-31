import sys; from pathlib import Path
sys.path.insert(0, "research")
import holdout; holdout.CACHE = Path("research/pois/cache")
from holdout import Holdout
import numpy as np, pandas as pd
H = Holdout("school")
pd.set_option("display.width", 200)
sp = lambda H, rem: np.clip((Holdout.near_km(H, rem) - 1) / 4, 0, 1) * (H.T["pop"].values >= 1500)
print(H.evaluate({"near_km": Holdout.near_km, "school_far_pop": sp, "n5km": Holdout.n5km}, seeds=4).round(5).to_string())
