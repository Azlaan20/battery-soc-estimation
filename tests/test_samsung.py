"""Rules of the Samsung reader for damaged logs, on made-up data."""

import numpy as np
import pytest

from socest.datasets import SamsungArchive
from socest.datasets.samsung import usable_rows


def test_a_log_counts_up_to_its_first_defect():
    t = np.arange(0.0, 1000.0, 10.0)
    assert usable_rows(t) == 100
    hole = np.concatenate([t[:40], t[40:] + 200])
    assert usable_rows(hole) == 40
    back = np.concatenate([t[:60], t[60:] - 300])
    assert usable_rows(back) == 60
    assert usable_rows(np.concatenate([t[:40], t[40:] + 60])) == 100  # a hole of 70 s is bridged


def test_missing_archive_is_named(tmp_path):
    with pytest.raises(FileNotFoundError, match="download_data"):
        SamsungArchive(tmp_path / "none.zip")
