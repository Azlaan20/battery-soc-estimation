"""Run the estimators on recorded cell data and compare them with the counted charge."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

import numpy as np

from .cell import CellParams
from .datasets.record import CellRecord
from .estimators import _ECMFilter
from .thermal import ThermalModel


@dataclass
class SensorFault:
    """Errors added to the recorded signals, as a battery management system would see them."""

    current_bias: float = 0.0  # [A]
    current_gain: float = 1.0
    current_noise: float = 0.0  # [A]
    voltage_bias: float = 0.0  # [V]
    voltage_noise: float = 0.0  # [V]
    voltage_lsb: float = 0.0  # [V]
    temperature_bias: float = 0.0  # [K]

    def apply(self, rec: CellRecord, seed: int = 0) -> CellRecord:
        rng = np.random.default_rng(seed)
        n = len(rec.t)
        i = rec.current * self.current_gain + self.current_bias + self.current_noise * rng.standard_normal(n)
        v = rec.voltage + self.voltage_bias + self.voltage_noise * rng.standard_normal(n)
        if self.voltage_lsb > 0:
            v = np.round(v / self.voltage_lsb) * self.voltage_lsb
        return replace(rec, current=i, voltage=v, temperature=rec.temperature + self.temperature_bias)


@dataclass
class LabRun:
    soc: np.ndarray
    soc_sd: np.ndarray
    voltage_error: np.ndarray  # measured minus predicted voltage before the update [V]
    x: np.ndarray
    step_us: np.ndarray
    valid: np.ndarray  # state finite and covariance positive


def run_lab(filt: _ECMFilter, rec: CellRecord, model: ThermalModel | None = None) -> LabRun:
    """Feed one record to a filter. With ``model``, the parameters follow the measured cell temperature."""
    if abs(filt.dt - rec.dt) > 1e-9:
        raise ValueError(f"filter step {filt.dt} s and record step {rec.dt} s differ")
    n, m = len(rec.t), len(filt.x)
    x, sd, y = np.empty((n, m)), np.empty(n), np.empty(n)
    took, valid = np.empty(n), np.empty(n, bool)
    for k in range(n):
        t0 = time.perf_counter()
        if model is not None:
            filt.p = model.at(rec.temperature[k])
        if k == 0:
            y[k], _ = filt.correct(rec.current[k], rec.voltage[k])
        else:
            y[k], _ = filt.step(rec.current[k - 1], rec.current[k], rec.voltage[k])
        took[k] = 1e6 * (time.perf_counter() - t0)
        d = np.diag(filt.P)
        valid[k] = bool(np.all(np.isfinite(filt.x)) and np.all(np.isfinite(filt.P)) and np.all(d >= 0))
        x[k], sd[k] = filt.x, np.sqrt(max(d[0], 0.0))
    return LabRun(x[:, 0], sd, y, x, took, valid)


def open_loop_voltage(rec: CellRecord, soc: np.ndarray, params: CellParams | ThermalModel) -> np.ndarray:
    """Terminal voltage of the model for a given SOC course, without any correction. Starts from rest."""
    v1 = v2 = 0.0
    out = np.empty(len(rec.t))
    for k, (z, i, temp) in enumerate(zip(soc, rec.current, rec.temperature)):
        p = params.at(temp) if isinstance(params, ThermalModel) else params
        r0, r1, tau1, r2, tau2 = p.at(z)
        u = p.drive(i)
        out[k] = p.ocv(z) - v1 - v2 - r0 * u
        a1, a2 = np.exp(-rec.dt / tau1), np.exp(-rec.dt / tau2)
        v1 = a1 * v1 + r1 * (1 - a1) * u
        v2 = a2 * v2 + r2 * (1 - a2) * u
    return out


def soc_metrics(
    t: np.ndarray, soc: np.ndarray, ref: np.ndarray, sd: np.ndarray | None = None, skip: float = 600.0
) -> dict:
    """SOC errors in percentage points after ``skip`` seconds, and the time to stay within 5 and 3 points."""
    e = 100 * (soc - ref)
    w = t >= skip
    out = {
        "rmse_pp": float(np.sqrt(np.mean(e[w] ** 2))),
        "mae_pp": float(np.mean(np.abs(e[w]))),
        "max_pp": float(np.max(np.abs(e[w]))),
        "bias_pp": float(np.mean(e[w])),
        "final_pp": float(e[-1]),
    }
    for limit in (5, 3):
        bad = np.flatnonzero(np.abs(e) > limit)
        done = 0.0 if len(bad) == 0 else (float(t[bad[-1] + 1]) if bad[-1] + 1 < len(t) else float("inf"))
        out[f"time_to_stay_within_{limit}pp_s"] = done
    if sd is not None:
        out["coverage95"] = float(np.mean(np.abs(e[w]) <= 1.96 * 100 * sd[w]))
        out["interval_half_width_pp"] = float(np.mean(1.96 * 100 * sd[w]))  # coverage alone could be bought with this
    return out
