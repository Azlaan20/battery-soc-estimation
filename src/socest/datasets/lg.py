"""Adapter for the LG 18650HG2 dataset (tests by P. Kollmeyer, McMaster University), doi:10.17632/b5mj79w5w9.2, CC BY 4.0.

One new 3 Ah cell, six chamber temperatures. Files: "<temperature>/<date>_<time> <test>_<name>_<temperature>_LGHG2.mat"
with the structure ``meas``. Current is negative during discharge in the files and positive here. See docs/DATASET.md.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from .record import CellRecord, resample

FOLDERS = {40: "40degC", 25: "25degC", 10: "10degC", 0: "0degC", -10: "n10degC", -20: "n20degC"}
FIELDS = ("Time", "Current", "Voltage", "Battery_Temp_degC", "Ah")
_NAME = re.compile(r"^(?P<folder>[^/]+)/[\d-]+_[\d.]+ \d+_(?P<test>.+?)_(?:n?\d+degC)_LGHG2\.mat$")


def read_meas(data: bytes, name: str) -> dict[str, np.ndarray]:
    """Raw columns of one file, in the units and signs of the file."""
    try:
        mat = loadmat(io.BytesIO(data), squeeze_me=True, struct_as_record=False)
    except (ValueError, TypeError, OSError, EOFError, zlib.error, NotImplementedError) as e:
        raise ValueError(f"{name}: unreadable MAT file ({e})") from e
    if "meas" not in mat:
        raise ValueError(f"{name}: structure meas is missing")
    missing = [f for f in FIELDS if not hasattr(mat["meas"], f)]
    if missing:
        raise ValueError(f"{name}: missing columns {', '.join(missing)}")
    return {f: np.atleast_1d(np.asarray(getattr(mat["meas"], f), float)) for f in FIELDS}


class LGArchive:
    """Random access to the tests inside the published ZIP file, without unpacking it."""

    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run scripts/download_data.py first")
        self._zip = zipfile.ZipFile(path)
        self._files: dict[tuple[int, str], str] = {}
        temp = {v: k for k, v in FOLDERS.items()}
        for n in self._zip.namelist():
            m = _NAME.match(n)
            if m and m["folder"] in temp:
                self._files[(temp[m["folder"]], m["test"])] = n

    def tests(self, temperature: int) -> list[str]:
        return sorted(t for c, t in self._files if c == temperature)

    def load(self, temperature: int, test: str, dt: float = 1.0) -> CellRecord:
        """One test on a fixed time step, for example ``load(25, "UDDS")`` or ``load(-10, "HPPC")``."""
        key = (temperature, test)
        if key not in self._files:
            raise KeyError(f"no test {test} at {temperature} degC; available: {', '.join(self.tests(temperature))}")
        m = read_meas(self._zip.read(self._files[key]), f"{temperature} degC {test}")
        name = f"{test}@{temperature}degC"
        return resample(name, m["Time"], -m["Current"], m["Voltage"], m["Battery_Temp_degC"], -m["Ah"], dt)
