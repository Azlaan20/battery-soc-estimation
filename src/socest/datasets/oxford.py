"""Adapter for the Oxford Battery Degradation Dataset 1 (C. Birkl, D. Howey), uuid:03ba4b01-cfed-46d3-9b1a-7d4a7bdf6fac, ODbL 1.0.

Eight 740 mAh pouch cells, aged at 40 degC with a drive cycle, and checked every 100 cycles with a 1C cycle (740 mA) and a slow
cycle (40 mA). In the files, time is in days, charge in mAh, and there is no current column. See docs/DATASET.md.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from .record import CellRecord, resample

RATED_AH = 0.740
TESTS = ("C1ch", "C1dc", "OCVch", "OCVdc")


class OxfordDataset:
    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run scripts/download_data.py first")
        data = loadmat(path, squeeze_me=True, struct_as_record=False)
        self._cells = {int(k[4:]): v for k, v in data.items() if re.fullmatch(r"Cell\d+", k)}
        if not self._cells:
            raise ValueError(f"{path.name}: no cells found")

    @property
    def cells(self) -> list[int]:
        return sorted(self._cells)

    def checkups(self, cell: int) -> list[int]:
        """Cycle numbers of the check-ups of one cell."""
        return sorted(int(n[3:]) for n in self._cells[cell]._fieldnames)

    def _test(self, cell: int, cycle: int, test: str):
        if test not in TESTS:
            raise KeyError(f"unknown test {test}")
        c = getattr(self._cells[cell], f"cyc{cycle:04d}", None)
        s = getattr(c, test, None)
        if s is None:
            raise KeyError(f"cell {cell}, cycle {cycle}: no test {test}")
        return s

    def capacity_ah(self, cell: int, cycle: int, test: str = "OCVdc") -> float:
        """Charge of one complete discharge or charge [Ah]."""
        q = np.asarray(self._test(cell, cycle, test).q, float)
        return float(np.nanmax(q) - np.nanmin(q)) / 1000.0

    def load(self, cell: int, cycle: int, test: str, dt: float = 1.0) -> CellRecord:
        """One test. The current is the slope of the counted charge, discharge positive."""
        s = self._test(cell, cycle, test)
        t = (np.asarray(s.t, float) - float(np.asarray(s.t, float)[0])) * 86400.0
        ah = -np.asarray(s.q, float) / 1000.0
        current = np.gradient(ah, t) * 3600.0
        # the slope of a rounded counter is noisy: a constant-current test has one current
        current = np.full_like(current, np.nanmedian(current))
        return resample(f"cell{cell} cycle{cycle} {test}", t, current, s.v, s.T, ah, dt)
