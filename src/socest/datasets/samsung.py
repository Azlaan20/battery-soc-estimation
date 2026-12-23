"""Adapter for the Samsung INR21700 30T dataset (P. Kollmeyer, McMaster University), doi:10.17632/9xyvy2njj3.2, CC BY 4.0.

One new 3 Ah cell, six chamber temperatures. Same tester, tests and file format as the LG dataset, only the names differ.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import numpy as np

from .lg import LGArchive, read_meas
from .record import CellRecord, resample

_NAME = re.compile(r"/(?P<t>-?\d+)degC/[\d-]+_[\d.]+ \d+_(?P<test>.+?)_-?\d+degC_IN21700_30T\.mat$")


MAX_HOLE_S = 90.0


def usable_rows(time: np.ndarray) -> int:
    """Rows before the first defect of the log: a hole above 90 s or a clock that runs backwards."""
    step = np.diff(time)
    bad = np.flatnonzero((step > MAX_HOLE_S) | (step < 0))
    return int(bad[0]) + 1 if len(bad) else len(time)


class SamsungArchive(LGArchive):
    """Random access to the tests inside the published ZIP file, without unpacking it."""

    max_pulse_hole_s = 150.0  # pulse test: longest hole that the charge counter may bridge

    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run scripts/download_data.py first")
        self._zip = zipfile.ZipFile(path)
        self._files = {(int(m["t"]), m["test"]): n for n in self._zip.namelist() if (m := _NAME.search(n))}

    def load(self, temperature: int, test: str, dt: float = 1.0) -> CellRecord:
        """As for the LG cell. In the pulse test the log has a hole of one to two minutes whenever a discharge to the next
        SOC level begins. The charge counter gives the current in it, but the voltage is unknown."""
        name = f"{test}@{temperature}degC"
        if (temperature, test) not in self._files:
            raise KeyError(name)
        m = read_meas(self._zip.read(self._files[(temperature, test)]), name)
        if test != "HPPC":
            end = usable_rows(m["Time"])
            m = {k: v[:end] for k, v in m.items()}
            return resample(name, m["Time"], -m["Current"], m["Voltage"], m["Battery_Temp_degC"], -m["Ah"], dt)
        on, step = np.abs(m["Current"]) > 0.02, np.diff(m["Time"])
        i = np.flatnonzero((step > 30) & (on[:-1] != on[1:]))
        mean = np.diff(m["Ah"])[i] * 3600 / step[i]
        if np.any(np.abs(mean - m["Current"][i + 1]) > 0.05):
            raise ValueError(f"{name}: the counted charge does not explain a hole in the log")
        rest = {k: v[i + 1] for k, v in m.items()} | {"Time": m["Time"][i] + 0.1, "Current": mean}
        holes = list(zip(m["Time"][i], m["Time"][i + 1]))
        m = {k: np.insert(v, i + 1, rest[k]) for k, v in m.items()}
        rec = resample(
            name, m["Time"], -m["Current"], m["Voltage"], m["Battery_Temp_degC"], -m["Ah"], dt, self.max_pulse_hole_s
        )
        for a, b in holes:
            rec.voltage[(rec.t + dt > a) & (rec.t < b)] = np.nan
        return rec
