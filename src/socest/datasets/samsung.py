"""Adapter for the Samsung INR21700 30T dataset (P. Kollmeyer, McMaster University), doi:10.17632/9xyvy2njj3.2, CC BY 4.0.

One new 3 Ah cell, six chamber temperatures. Same tester, tests and file format as the LG dataset, only the names differ.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .lg import LGArchive

_NAME = re.compile(r"/(?P<t>-?\d+)degC/[\d-]+_[\d.]+ \d+_(?P<test>.+?)_-?\d+degC_IN21700_30T\.mat$")


class SamsungArchive(LGArchive):
    """Random access to the tests inside the published ZIP file, without unpacking it."""

    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run scripts/download_data.py first")
        self._zip = zipfile.ZipFile(path)
        self._files = {(int(m["t"]), m["test"]): n for n in self._zip.namelist() if (m := _NAME.search(n))}
