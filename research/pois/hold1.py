import sys; from pathlib import Path
sys.path.insert(0, "research")
import holdout
holdout.CACHE = Path("research/pois/cache")
from holdout import Holdout
import pandas as pd
H = Holdout("fire")
pd.set_option("display.width", 200)
print(H.evaluate({"near_km": Holdout.near_km, "far_pop": Holdout.far_pop, "n5km": Holdout.n5km}, seeds=10).round(5).to_string())
