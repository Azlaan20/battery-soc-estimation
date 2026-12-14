"""Battery-management-system style measurement errors."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class SensorErrors:
    current_bias: float = 0.020        # [A] offset of the (shunt/Hall) current sensor
    current_gain: float = 1.005        # 0.5 % gain error
    current_noise: float = 0.010       # [A]
    voltage_noise: float = 0.002       # [V]
    voltage_lsb: float = 0.001         # [V] ADC resolution


def measure(i_true: np.ndarray, v_true: np.ndarray, err: SensorErrors | None = None, seed: int = 0):
    err = err or SensorErrors()
    rng = np.random.default_rng(seed)
    i_m = i_true * err.current_gain + err.current_bias + rng.normal(0, err.current_noise, len(i_true))
    v_m = v_true + rng.normal(0, err.voltage_noise, len(v_true))
    v_m = np.round(v_m / err.voltage_lsb) * err.voltage_lsb
    return i_m, v_m
