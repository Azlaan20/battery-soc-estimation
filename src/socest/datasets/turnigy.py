"""Adapter for the Turnigy Graphene 5000mAh 65C dataset (P. Kollmeyer and M. Skells, McMaster University),
doi:10.17632/4fx8cjprxm.1, CC BY 4.0. One pouch cell of 5 Ah.

Same tester, tests and columns as the Samsung dataset, but as single files instead of one archive.
"""

from __future__ import annotations

import re
from pathlib import Path

from .samsung import SamsungArchive

_NAME = re.compile(r"^[\d-]+_[\d.]+[ _](?P<series>\d+)_(?P<test>.+?)_(?P<t>-?\d+)degC_Turnigy_Graphene\.mat$")
REPEATED = {("780", "UDDS"), ("787", "HPPC")}  # measured twice at 25 degC. The log of this UDDS is damaged


class _Folder:
    def __init__(self, path: Path):
        self.path = path

    def read(self, name: str) -> bytes:
        return (self.path / name).read_bytes()


class TurnigyArchive(SamsungArchive):
    """The tests in a folder of single files."""

    max_pulse_hole_s = (
        2000.0  # at 25 and 40 degC the log misses the first 5 minutes of each discharge between two pulses
    )

    def __init__(self, path: str | Path):
        path = Path(path)
        self._files = {}
        for f in sorted(path.glob("*.mat")):
            m = _NAME.match(f.name)
            if m and (m["series"], m["test"]) not in REPEATED:
                self._files[(int(m["t"]), m["test"])] = f.name
        if not self._files:
            raise FileNotFoundError(f"no measurements in {path}; run scripts/download_data.py first")
        self._zip = _Folder(path)  # type: ignore[assignment]
