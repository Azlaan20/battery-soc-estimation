"""Adapter for the Panasonic 18650PF dataset (P. Kollmeyer, University of Wisconsin-Madison), doi:10.17632/wykht8y7tg.1, CC BY 4.0.

One new 2.9 Ah cell, five chamber temperatures. Same tester format as the LG dataset: structure ``meas``, current negative
during discharge in the files and positive here. The tests with rising temperature ("Trise") are not used.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from .lg import read_meas
from .record import CellRecord, resample

_NAME = re.compile(r"/(?P<sign>-?)(?P<t>\d+)degC/[^/]+/[\d-]+_[\d.]+ n?\d+degC_(?P<test>.+)_Pan18650PF\.mat$")
_OCV = re.compile(r"/25degC/.*C20 OCV Test_C20_25dC\.mat$")
_STEPS = re.compile(r"/(?P<sign>-?)(?P<t>\d+)degC/5 pulse[^/]*/[\d-]+_[\d.]+ \d+_dis5_10p\.mat$")
_ALIAS = {"5pulse_hppc": "HPPC", "hwfta": "HWFET", "hwftb": "HWFETb"}


class PanasonicArchive:
    """Random access to the tests inside the published ZIP file, without unpacking it."""

    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run scripts/download_data.py first")
        self._zip = zipfile.ZipFile(path)
        self._files: dict[tuple[int, str], str] = {}
        for n in self._zip.namelist():
            if m := _NAME.search(n):
                test = _ALIAS.get(m["test"].lower(), m["test"])
                self._files[(int(m["sign"] + m["t"]), test)] = n
            elif _OCV.search(n):
                self._files[(25, "C20DisCh")] = n
            elif m := _STEPS.search(n):
                self._files[(int(m["sign"] + m["t"]), "steps")] = n

    def tests(self, temperature: int) -> list[str]:
        return sorted(t for c, t in self._files if c == temperature)

    def load(self, temperature: int, test: str, dt: float = 1.0) -> CellRecord:
        """One test on a fixed time step, for example ``load(25, "UDDS")`` or ``load(-10, "HPPC")``."""
        key = (temperature, test)
        if key not in self._files:
            raise KeyError(f"no test {test} at {temperature} degC; available: {', '.join(self.tests(temperature))}")
        name = f"{test}@{temperature}degC"
        m = read_meas(self._zip.read(self._files[key]), name)
        gap = 90.0
        if test == "HPPC":
            m, holes = self._merge_steps(temperature, m)
            gap = 310.0
        elif test == "C20DisCh":  # the log pauses for hours after the charge
            stop = np.flatnonzero(np.diff(m["Time"]) > 3600)
            m = {k: v[: stop[0] + 1] if len(stop) else v for k, v in m.items()}
        rec = resample(name, m["Time"], -m["Current"], m["Voltage"], m["Battery_Temp_degC"], -m["Ah"], dt, gap)
        if test == "HPPC":
            for a, b in holes:
                rec.voltage[(rec.t + dt > a) & (rec.t < b)] = np.nan
        return rec

    def _merge_steps(self, temperature: int, pulses: dict[str, np.ndarray]) -> tuple[dict, list[tuple[float, float]]]:
        """The pulse test is split: one file has the pulses, a second one the discharges to the next SOC level.

        The log has holes: the first minute of each discharge and the first 5 minutes after it. The charge counter
        gives the current in them, but the voltage is unknown. The holes are returned.
        """
        names = [self._files[(temperature, t)] for t in ("HPPC", "steps")]
        begin = []
        for n in names:
            stamp = loadmat(io.BytesIO(self._zip.read(n)), squeeze_me=True, struct_as_record=False)["meas"].TimeStamp
            begin.append(datetime.strptime(str(stamp[0]), "%m/%d/%Y %I:%M:%S %p"))
        steps = read_meas(self._zip.read(names[1]), f"steps@{temperature}degC")
        steps["Time"] = steps["Time"] + (begin[1] - begin[0]).total_seconds()
        use = steps["Time"] <= pulses["Time"][-1]
        both = {k: np.concatenate([pulses[k], steps[k][use]]) for k in pulses}
        order = np.argsort(both["Time"], kind="stable")
        m = {k: v[order] for k, v in both.items()}
        on, step = np.abs(m["Current"]) > 0.02, np.diff(m["Time"])
        i = np.flatnonzero((step > 30) & (on[:-1] != on[1:]))
        mean = np.diff(m["Ah"])[i] * 3600 / step[i]
        if np.any(np.abs(mean - m["Current"][i + 1]) > 0.05):
            raise ValueError(f"pulse test at {temperature} degC: the counted charge does not explain a hole in the log")
        rest = {k: v[i + 1] for k, v in m.items()} | {"Time": m["Time"][i] + 0.1, "Current": mean}
        holes = list(zip(m["Time"][i], m["Time"][i + 1]))
        return {k: np.insert(v, i + 1, rest[k]) for k, v in m.items()}, holes
