"""Identify OCV and 2RC parameters from measured laboratory tests: a C/20 cycle and pulse tests (HPPC).

The simulated identification in ``identify.py`` relies on exact marks of a known profile. Here the tests are found in the
data, and all pulses of one SOC level are fitted together by least squares on the measured voltage.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import least_squares, nnls
from scipy.signal import lfilter

from .cell import CellParams
from .datasets.record import CellRecord
from .thermal import ThermalModel


def ocv_from_slow_cycle(
    rec: CellRecord, points: int = 101, smooth: int = 5, discharge_share: float = 0.5
) -> tuple[np.ndarray, np.ndarray, dict]:
    """OCV(SOC) as the mean of a slow discharge and the following slow charge, each normalised to its own charge.

    Returns the SOC grid, the OCV and the two capacities [Ah]. The half difference of the branches (overvoltage and
    hysteresis) is returned as ``half_gap_mv``. ``discharge_share = 1`` uses the discharge branch alone: a cell that is
    discharged stays near it, and it does not depend on where the slow charge stopped.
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
    mean = discharge_share * vd + (1 - discharge_share) * vc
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
    i0: float = float("inf")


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
    i0_grid=(float("inf"),),
) -> list[PulseLevel]:
    """Fit R0, R1 and R2 for each SOC level of a pulse test, with one pair of time constants for the whole test.

    The part between two long rests is fitted as a whole: pulses, short rests and the slow discharge to the next level.
    The rested voltage at the start fixes the offset of the OCV curve for this level, so an error of the SOC scale does
    not become a resistance. For given time constants the model is linear, and the resistances follow from non-negative
    least squares. The time constants are the pair with the smallest total error: fitted per level they ran into their
    limits, because a pulse test does not determine them well. The same search finds ``i0``, the current above which
    the resistances fall (see ``CellParams.drive``). It needs pulses of different size.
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
        known = np.isfinite(v)  # samples without a voltage carry current, but have no weight
        w = np.where(active, 3.0, 1.0) * (~edge & known)
        drop = np.where(known, ocv[part] + rested - ocv[part][0] - v, 0.0)
        parts.append((soc[part], i, drop, w, active & ~edge & known))
    if len(parts) < 3:
        raise ValueError(f"{rec.name}: fewer than three pulse levels found")

    best = None
    for i0 in i0_grid:
        drives = [CellParams(i0=i0).drive(i) for _, i, _, _, _ in parts]
        for tau1 in tau1_grid:
            for tau2 in tau2_grid:
                fits = [
                    nnls(_responses(u, rec.dt, tau1, tau2) * w[:, None], drop * w)
                    for u, (_, _, drop, w, _) in zip(drives, parts)
                ]
                cost = sum(r**2 for _, r in fits)
                if best is None or cost < best[0]:
                    best = (cost, i0, tau1, tau2, [x for x, _ in fits])
    assert best is not None
    _, i0, tau1, tau2, resistances = best
    out = []
    for (z, i, drop, _, use), r in zip(parts, resistances):
        r = np.maximum(r, 1e-5)
        err = (_responses(CellParams(i0=i0).drive(i), rec.dt, tau1, tau2) @ r - drop)[use]
        pulses = int(np.sum(np.diff(use.astype(int)) == 1))
        rmse = float(1e3 * np.sqrt(np.mean(err**2)))
        out.append(
            PulseLevel(float(z[use].mean()), float(r[0]), float(r[1]), tau1, float(r[2]), tau2, rmse, pulses, float(i0))
        )
    return sorted(out, key=lambda p: p.soc)


def to_params(levels: list[PulseLevel], grid, ocv_soc, ocv_v, capacity_ah: float) -> CellParams:
    """Bring identified levels to a common SOC grid (logarithmic interpolation, ends held)."""
    s = np.array([p.soc for p in levels])
    tab = {
        n: np.exp(np.interp(grid, s, np.log([getattr(p, n) for p in levels])))
        for n in ("r0", "r1", "tau1", "r2", "tau2")
    }
    return CellParams(
        capacity_ah=capacity_ah, soc_grid=np.asarray(grid), ocv_soc=ocv_soc, ocv_v=ocv_v, i0=levels[0].i0, **tab
    )


def refine_on_cycles(
    model: ThermalModel, records: list[CellRecord], capacities: list[float], lowest_soc: float = 0.1
) -> tuple[ThermalModel, dict]:
    """Adjust the resistances of the pulse tests to recorded driving profiles, all temperatures in one fit.

    A pulse test excites the cell for seconds and hardly warms it. A drive lasts hours, and in the cold it warms the cell
    by 15 K or more. For each temperature of the model, R0, R1 and R2 get one factor each and one slope over SOC,
    and the current ``i0`` is fitted, plus one pair of time constants for all. Between the temperatures the measured cell temperature interpolates, as in
    ``ThermalModel``. Weak priors keep unexcited values in place:
    factors around 1 (a factor of 2 costs as much as 10 mV in one record) and ``i0`` around 6 A.
    """
    sets, temps = model.sets, model.temperatures
    n = len(sets)
    data = []
    for r, q in zip(records, capacities):
        z = r.soc(q)
        x = np.clip(r.temperature, temps[0], temps[-1])
        w = np.stack([np.interp(x, temps, np.eye(n)[k]) for k in range(n)])  # weight of each parameter set
        tabs = [
            sum(w[k] * np.log(np.interp(z, s.soc_grid, getattr(s, name))) for k, s in enumerate(sets))
            for name in ("r0", "r1", "r2")
        ]
        use = z > lowest_soc
        data.append(
            (r, w, 2 * z - 1, tabs, sets[0].ocv(z) - r.voltage, use, 100.0 / np.sqrt(use.sum()))
        )  # 10 mV counts as 1

    def split(x):
        return x[: 6 * n].reshape(6, n), x[6 * n : 7 * n], np.exp(x[7 * n :])

    def residuals(x):
        scale, log_i0, tau = split(x)
        out = [x[: 3 * n] / np.log(2.0), x[3 * n : 6 * n] / np.log(2.0), log_i0 - np.log(6.0), np.log(tau / start_tau)]
        for r, w, y, tabs, drop, use, weight in data:
            i0 = np.exp(log_i0 @ w)
            u = i0 * np.arcsinh(r.current / i0)
            r0, r1, r2 = (np.exp(t + s @ w + y * (g @ w)) for t, s, g in zip(tabs, scale[:3], scale[3:]))
            v = r0 * u
            for res, a in ((r1, np.exp(-r.dt / tau[0])), (r2, np.exp(-r.dt / tau[1]))):
                v = v + lfilter([0.0, 1 - a], [1.0, -a], res * u)
            out.append((drop - v)[use] * weight)
        return np.concatenate(out)

    start_tau = np.array([30.0, 1000.0])
    x0 = np.concatenate([np.zeros(6 * n), np.full(n, np.log(6.0)), np.log(start_tau)])
    fit = least_squares(residuals, x0, method="trf", x_scale=1.0, xtol=1e-5, ftol=1e-6, max_nfev=40)
    scale, log_i0, tau = split(fit.x)
    new = [
        replace(
            s,
            r0=s.r0 * np.exp(scale[0, k] + (2 * s.soc_grid - 1) * scale[3, k]),
            r1=s.r1 * np.exp(scale[1, k] + (2 * s.soc_grid - 1) * scale[4, k]),
            r2=s.r2 * np.exp(scale[2, k] + (2 * s.soc_grid - 1) * scale[5, k]),
            tau1=np.full_like(s.tau1, tau[0]),
            tau2=np.full_like(s.tau2, tau[1]),
            i0=float(np.exp(log_i0[k])),
        )
        for k, s in enumerate(sets)
    ]
    info = {
        "temperatures": temps.tolist(),
        "scale_r0_r1_r2": np.exp(scale[:3]).round(4).tolist(),
        "slope_r0_r1_r2": scale[3:].round(4).tolist(),
        "i0": np.exp(log_i0).round(3).tolist(),
        "tau": tau.round(2).tolist(),
        "evaluations": int(fit.nfev),
    }
    return ThermalModel(temps, new), info
