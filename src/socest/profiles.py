"""Test profiles: HPPC characterisation test and a synthetic EV drive cycle."""

from __future__ import annotations

import numpy as np


def hppc_profile(
    capacity_ah: float,
    dt: float = 1.0,
    soc_step: float = 0.1,
    rest_s: float = 3600.0,
    pulse_c: float = 1.0,
    n_levels: int = 9,
):
    """Hybrid pulse power characterisation (simplified, after the USABC/INL manual).

    Starts from a fully rested, fully charged cell. At each SOC level:
    10 s discharge pulse, 40 s rest, 10 s charge pulse (0.75x), then a C/2
    discharge of ``soc_step`` and a long rest for the next OCV point.
    Returns (current [A], list of dicts with the sample indices of each level).
    """
    c = capacity_ah
    cur, marks = [], []

    def seg(i, seconds):
        cur.extend([i] * round(seconds / dt))

    seg(0.0, 60)
    for _ in range(n_levels):
        m = {"rest_end": len(cur) - 1}
        m["dis_start"] = len(cur)
        seg(pulse_c * c, 10)
        m["dis_end"] = len(cur)
        seg(0.0, 40)
        m["chg_start"] = len(cur)
        seg(-0.75 * pulse_c * c, 10)
        m["chg_end"] = len(cur)
        seg(0.0, 40)
        m["cc_start"] = len(cur)
        seg(0.5 * c, soc_step * 3600 / 0.5)
        m["relax_start"] = len(cur)
        seg(0.0, rest_s)
        m["relax_end"] = len(cur) - 1
        marks.append(m)
    return np.asarray(cur, float), marks


def drive_cycle_current(capacity_ah: float, duration_s: float = 18000.0, dt: float = 1.0, seed: int = 0):
    """Synthetic EV cell current: urban stop-and-go, suburban and motorway phases with
    regenerative braking, scaled to one cell of a ~400 V pack (mean ~0.25 C, peaks ~1.5 C).

    Speed is generated phase by phase; power from a road-load model
    P = (m a + 0.5 rho cd A v^2 + m g crr) v, regen limited to 60 % of braking power.
    """
    rng = np.random.default_rng(seed)
    t = np.arange(0.0, duration_s, dt)
    v = np.zeros_like(t)
    k = 0
    phases = [("urban", 14.0, 500), ("suburban", 22.0, 400), ("motorway", 33.0, 500), ("urban", 12.0, 400)]
    while k < len(t):
        for _name, vmax, length in phases:
            end = min(k + int(length / dt), len(t))
            n = end - k
            if n <= 0:
                break
            # stop-and-go segments of random length and target speed
            j = 0
            while j < n:
                seg = int(rng.uniform(40, 120) / dt)
                target = rng.uniform(0.4, 1.0) * vmax
                ramp = np.minimum(1.0, np.arange(seg) * dt / 12.0)
                stop = 0 if vmax > 20 else int(rng.uniform(5, 20) / dt)
                prof = np.concatenate([target * ramp, np.zeros(stop)])
                m = min(len(prof), n - j)
                v[k + j : k + j + m] = prof[:m]
                j += m
            k = end
    # smooth speed (driver + powertrain dynamics)
    kern = np.ones(int(8 / dt)) / int(8 / dt)
    v = np.convolve(v, kern, mode="same")
    a = np.gradient(v, dt)
    m_veh, cd_a, crr, rho, g = 1900.0, 0.62, 0.009, 1.2, 9.81
    p_wheel = (m_veh * a + 0.5 * rho * cd_a * v**2 + m_veh * g * crr) * v
    p_batt = np.where(p_wheel > 0, p_wheel / 0.9 + 400.0, 0.6 * p_wheel * 0.9 + 400.0)  # 400 W auxiliaries
    n_series, n_parallel, v_nom = 108, 48, 3.7  # pack: 108s48p of 3 Ah cells (~58 kWh, ~400 V)
    i_cell = p_batt / (n_series * v_nom) / n_parallel
    return t, v, i_cell * capacity_ah / 3.0
