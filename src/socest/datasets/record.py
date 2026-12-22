"""One measured test in the conventions of this package: SI units, discharge current positive."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class CellRecord:
    """Equally spaced samples. Current and voltage are means over the interval that starts at ``t``."""

    name: str
    t: np.ndarray  # [s]
    current: np.ndarray  # [A], discharge positive
    voltage: np.ndarray  # [V]
    temperature: np.ndarray  # [degC]
    discharged_ah: np.ndarray  # counted by the tester up to ``t`` [Ah]

    def __post_init__(self) -> None:
        n = len(self.t)
        for field in ("current", "voltage", "temperature", "discharged_ah"):
            if len(getattr(self, field)) != n:
                raise ValueError(f"{self.name}: {field} has {len(getattr(self, field))} samples, expected {n}")

    @property
    def dt(self) -> float:
        return float(self.t[1] - self.t[0])

    def soc(self, capacity_ah: float, start: float = 1.0) -> np.ndarray:
        """Reference SOC: counted charge divided by the reference capacity, from a known start."""
        return start - (self.discharged_ah - self.discharged_ah[0]) / capacity_ah


def resample(
    name, t, current, voltage, temperature, discharged_ah, dt: float = 1.0, max_gap: float = 90.0
) -> CellRecord:
    """Bring raw samples with changing rate to a fixed step.

    The means come from cumulative trapezoidal integrals, so no charge is lost. Rows with missing values are dropped,
    repeated time stamps are merged. A gap above ``max_gap`` seconds is an error, not something to interpolate.
    """
    raw = np.column_stack([np.asarray(a, float) for a in (t, current, voltage, temperature, discharged_ah)])
    raw = raw[np.all(np.isfinite(raw), axis=1)]
    if len(raw) < 2:
        raise ValueError(f"{name}: fewer than two valid samples")
    raw = raw[np.argsort(raw[:, 0], kind="stable")]
    raw = raw[np.append(np.diff(raw[:, 0]) > 0, True)]  # the last sample of a repeated time stamp counts
    ts = raw[:, 0] - raw[0, 0]
    if np.max(np.diff(ts)) > max_gap:
        raise ValueError(f"{name}: gap of {np.max(np.diff(ts)):.0f} s in the data")
    grid = np.arange(0.0, ts[-1], dt)
    if len(grid) < 2:
        raise ValueError(f"{name}: shorter than two steps of {dt} s")
    grid = grid[:-1] if grid[-1] + dt > ts[-1] else grid

    def mean(x):
        total = np.concatenate([[0.0], np.cumsum(np.diff(ts) * (x[1:] + x[:-1]) / 2)])
        return (np.interp(grid + dt, ts, total) - np.interp(grid, ts, total)) / dt

    ah = np.interp(grid, ts, raw[:, 4])
    return CellRecord(name, grid, mean(raw[:, 1]), mean(raw[:, 2]), mean(raw[:, 3]), ah - ah[0])
