import sys; sys.path.insert(0, "research")
import numpy as np, pandas as pd
from screen import ctx, screen
C = ctx()
F, D = C.F, C.D
print(F.shape, D.shape)
print([c for c in D.columns][:400])
