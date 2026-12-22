"""Identify OCV and 2RC parameters from measured laboratory tests: a C/20 cycle and pulse tests (HPPC).

The simulated identification in ``identify.py`` relies on exact marks of a known profile. Here the tests are found in the
data, and all pulses of one SOC level are fitted together by least squares on the measured voltage.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import nnls
from scipy.signal import lfilter

from .cell import CellParams
from .datasets.record import CellRecord


def ocv_from_slow_cycle(rec: CellRecord, points: int = 101, smooth: int = 5) -> tuple[np.ndarray, np.ndarray, dict]:
    """OCV(SOC) as the mean of a slow discharge and the following slow charge, each normalised to its own charge.

    Returns the SOC grid, the OCV and the two capacities [Ah]. The half difference of the branches (overvoltage and
    hysteresis) is returned as ``half_gap_mv``.
    """
    dis, cha = rec.current > 0.05, rec.current < -0.05
    if dis.sum() < 100 or cha.sum() < 100:
        raise ValueError(f"{rec.name}: needs a slow discharge and a slow charge")
    grid = np.linspace(0, 1, points)

    def branch(mask, sign):
        k = np.flatnonzero(mask)
        q = rec.discharged_ah[k[0] : k[-1] + 1]
        v = rec.voltage[k[0] : k[-1] + 1]
        total = abs(q[-1] - q[0])
        soc = 1 - (q - q[0]) / total if sign > 0 else (q[0] - q) / total
        o = np.argsort(soc, kind="stable")
        return np.interp(grid, soc[o], v[o]), total

    vd, qd = branch(dis, 1)
    vc, qc = branch(cha, -1)
    mean = 0.5 * (vd + vc)
    if smooth > 1:  # keeps the ends, where the curve is steep
        kernel = np.ones(smooth) / smooth
        inner = np.convolve(mean, kernel, "valid")
        h = smooth // 2
        lo, hi = max(h, 5), points - max(h, 5)
        mean[lo:hi] = inner[lo - h : hi - h]
    v = np.maximum.accumulate(mean + 1e-9 * np.arange(points))
    v += 1e-7 * np.arange(points)
    info = {"discharge_ah": qd, "charge_ah": qc, "half_gap_mv": float(1e3 * np.median(vc - vd) / 2)}
    return grid, v, info


@dataclass
class PulseLevel:
    soc: float
    r0: float
    r1: float
    tau1: float
    r2: float
    tau2: float
    rmse_mv: float
    pulses: int


def _pulse_groups(rec: CellRecord, min_rest: float = 1500.0) -> list[slice]:
    """Split the pulse test at its long rests: each part holds the pulses of one SOC level."""
    rest = np.abs(rec.current) < 0.02
    edges = np.flatnonzero(np.diff(np.concatenate([[0], rest.astype(int), [0]])))
    starts, ends = edges[::2], edges[1::2]
    long = [(a, b) for a, b in zip(starts, ends) if (b - a) * rec.dt >= min_rest]
    if not long:
        raise ValueError(f"{rec.name}: no long rests found")
    keep = int(30 / rec.dt)
    bounds = [0] + [max(b - keep, 0) for _, b in long]
    return [slice(a, b) for a, b in zip(bounds, [*bounds[1:], len(rec.t)]) if b - a > 60 / rec.dt]


def _responses(i: np.ndarray, dt: float, tau1: float, tau2: float) -> np.ndarray:
    """Voltage drop for 1 ohm in each element: R0, R1 and R2. The model is linear in the resistances."""
    cols = [i]
    for tau in (tau1, tau2):
        a = np.exp(-dt / tau)
        cols.append(lfilter([0.0, 1 - a], [1.0, -a], i))
    return np.column_stack(cols)


def identify_pulses(
    rec: CellRecord,
    ocv_soc: np.ndarray,
    ocv_v: np.ndarray,
    capacity_ah: float,
    tau1_grid=(3.0, 5.0, 8.0, 12.0, 20.0, 30.0),
    tau2_grid=(60.0, 100.0, 150.0, 250.0, 400.0, 700.0),
) -> list[PulseLevel]:
    """Fit R0, R1 and R2 for each SOC level of a pulse test, with one pair of time constants for the whole test.

    The part between two long rests is fitted as a whole: pulses, short rests and the slow discharge to the next level.
    The rested voltage at the start fixes the offset of the OCV curve for this level, so an error of the SOC scale does
    not become a resistance. For given time constants the model is linear, and the resistances follow from non-negative
    least squares. The time constants are the pair with the smallest total error: fitted per level they ran into their
    limits, because a pulse test does not determine them well.
    """
    last = np.flatnonzero(rec.discharged_ah >= rec.discharged_ah.max() - 1e-3)[
        0
    ]  # the recharge is not part of the test
    end = min(last + int(60 / rec.dt), len(rec.t))
    soc = rec.soc(capacity_ah)
    ocv = np.interp(soc, ocv_soc, ocv_v)
    parts = []
    for g in _pulse_groups(rec):
        part = slice(g.start, min(g.stop, end))
        i, v = rec.current[part], rec.voltage[part]
        active = np.abs(i) > 0.3
        if len(i) < 60 / rec.dt or active.sum() * rec.dt < 20 or np.max(np.abs(i)) < 1.0:
            continue
        rested = v[: max(int(5 / rec.dt), 1)].mean()
        edge = np.concatenate([[False], np.abs(np.diff(i)) > 0.3])  # samples that contain an edge
        w = np.where(active, 3.0, 1.0) * ~edge
        parts.append((soc[part], i, ocv[part] + rested - ocv[part][0] - v, w, active & ~edge))
    if len(parts) < 3:
        raise ValueError(f"{rec.name}: fewer than three pulse levels found")

    best = None
    for tau1 in tau1_grid:
        for tau2 in tau2_grid:
            fits = [nnls(_responses(i, rec.dt, tau1, tau2) * w[:, None], drop * w) for _, i, drop, w, _ in parts]
            cost = sum(r**2 for _, r in fits)
            if best is None or cost < best[0]:
                best = (cost, tau1, tau2, [x for x, _ in fits])
    assert best is not None
    _, tau1, tau2, resistances = best
    out = []
    for (z, i, drop, _, use), r in zip(parts, resistances):
        r = np.maximum(r, 1e-5)
        err = (_responses(i, rec.dt, tau1, tau2) @ r - drop)[use]
        pulses = int(np.sum(np.diff(use.astype(int)) == 1))
        rmse = float(1e3 * np.sqrt(np.mean(err**2)))
        out.append(PulseLevel(float(z[use].mean()), float(r[0]), float(r[1]), tau1, float(r[2]), tau2, rmse, pulses))
    return sorted(out, key=lambda p: p.soc)


def to_params(levels: list[PulseLevel], grid, ocv_soc, ocv_v, capacity_ah: float) -> CellParams:
    """Bring identified levels to a common SOC grid (logarithmic interpolation, ends held)."""
    s = np.array([p.soc for p in levels])
    tab = {
        n: np.exp(np.interp(grid, s, np.log([getattr(p, n) for p in levels])))
        for n in ("r0", "r1", "tau1", "r2", "tau2")
    }
    return CellParams(capacity_ah=capacity_ah, soc_grid=np.asarray(grid), ocv_soc=ocv_soc, ocv_v=ocv_v, **tab)
