"""Record a submission's public score: python -I src/setscore.py NAME SCORE ZINDI_ID  (fills subs/log.csv)."""
import sys

import pandas as pd

name, score, zid = sys.argv[1], float(sys.argv[2]), sys.argv[3]
log = pd.read_csv("subs/log.csv")
assert (log["name"] == name).sum() == 1, name
log.loc[log["name"] == name, "public_score"] = score
log.loc[log["name"] == name, "zindi_id"] = zid
log.to_csv("subs/log.csv", index=False)
print(log[log["name"] == name][["name", "public_score", "zindi_id"]].to_string(index=False))
