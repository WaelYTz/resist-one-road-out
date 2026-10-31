"""Dry run of `gradprobe.py step`: prints the step and its predicted public RMSE, writes nothing.
Usage: python -I src/dry_step.py BASE NEW PROBE... [--dirs-from X]   (run from the repository root)"""
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, "src")
import numpy as np  # noqa: E402

import gradprobe as gp  # noqa: E402
from lbcal import SCORED  # noqa: E402

captured = {}
gp.write_sub = lambda pred, name, note="", meta=None: captured.update(pred=pred.values, meta=meta)
sys.argv = ["gradprobe.py", "step"] + sys.argv[1:]
gp.main()
F = gp.feature_table()
sc = F["region"].isin(SCORED).values
yh = np.load(gp.SUBS / f"{captured['meta']['grad_step']['base']}.npy")
d = captured["pred"] - yh
print("rms change %.6f, max |change| %.5f" % (np.sqrt(np.mean(d[sc] ** 2)), np.abs(d[sc]).max()))
