"""Capacity update of an aged cell from a slow discharge, and a simple model of a cell without pulse tests."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .cell import CellParams
from .datasets.record import CellRecord


def charge_between(rec: CellRecord, v_high: float, v_low: float) -> float:
    """Charge [Ah] of a slow discharge between two voltages."""
    if not (rec.voltage[0] >= v_high > v_low >= rec.voltage[-1]):
        raise ValueError(f"{rec.name}: the discharge does not cover {v_high} V to {v_low} V")
    q = np.interp([-v_high, -v_low], np.maximum.accumulate(-rec.voltage), rec.discharged_ah)
    return float(q[1] - q[0])


def update_capacity(fresh: CellRecord, aged: CellRecord, fresh_capacity_ah: float, v_high=4.1, v_low=3.4) -> float:
    """Capacity of the aged cell from a partial slow discharge.

    Assumes that the window covers the same share of the capacity as in the fresh cell. This is only approximately true,
    because ageing also changes the shape of the OCV curve.
    """
    return fresh_capacity_ah * charge_between(aged, v_high, v_low) / charge_between(fresh, v_high, v_low)


def identify_constant_current(
    load: CellRecord, slow_dis: CellRecord, slow_cha: CellRecord, r0=0.022, tau=60.0
) -> CellParams:
    """Model from a 1C discharge and a slow cycle only.

    Without pulses, the series resistance and the time constant are not identifiable. They are assumed. The total resistance follows
    from the difference between the OCV and the voltage under load.
    """
    capacity = slow_dis.discharged_ah[-1]
    grid = np.linspace(0, 1, 101)
    vd = np.interp(grid, slow_dis.soc(capacity)[::-1], slow_dis.voltage[::-1])
    vc = np.interp(grid, slow_cha.discharged_ah / slow_cha.discharged_ah[-1], slow_cha.voltage)
    ocv = np.maximum.accumulate((vd + vc) / 2) + 1e-7 * np.arange(101)
    soc, i = load.soc(capacity), float(np.median(load.current))
    level = np.array([0.03, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9])
    total = np.interp(level, soc[::-1], ((np.interp(soc, grid, ocv) - load.voltage) / i)[::-1])
    one = np.ones(len(level))
    return CellParams(
        capacity_ah=float(capacity),
        soc_grid=level,
        r0=r0 * one,
        r1=np.maximum(total - r0, 1e-3),
        tau1=tau * one,
        r2=1e-5 * one,
        tau2=tau * one,
        ocv_soc=grid,
        ocv_v=ocv,
    )


def with_capacity(p: CellParams, capacity_ah: float) -> CellParams:
    return replace(p, capacity_ah=capacity_ah)
