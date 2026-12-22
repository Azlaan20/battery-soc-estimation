"""Identify a 2RC model (OCV curve and SOC-dependent R0, R1, tau1, R2, tau2) from HPPC data.

Only the measured current and voltage are used, as on a real cell tester:
- OCV points: rested voltage at the end of each 1 h relaxation (plus the initial rest),
  SOC from coulomb counting of the test current.
- R0: instantaneous voltage step at the start of the 10 s discharge pulse.
- R1, tau1, R2, tau2: nonlinear least-squares fit of the relaxation after the
  C/2 discharge, V(t) = OCV - a1 exp(-t/tau1) - a2 exp(-t/tau2), with the
  pre-relaxation current used to convert the amplitudes into resistances.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

from .cell import CellParams


@dataclass
class HPPCResult:
    params: CellParams
    soc_levels: np.ndarray
    fit_rmse_mv: np.ndarray


def _fit_relaxation(t: np.ndarray, v: np.ndarray, i_before: float, t_load: float):
    """Fit V(t) = Voc - R1 i (1-e^{-T/tau1}) e^{-t/tau1} - R2 i (1-e^{-T/tau2}) e^{-t/tau2}."""

    def model(theta):
        voc, r1, tau1, r2, tau2 = theta
        a1 = r1 * i_before * (1 - np.exp(-t_load / tau1))
        a2 = r2 * i_before * (1 - np.exp(-t_load / tau2))
        return voc - a1 * np.exp(-t / tau1) - a2 * np.exp(-t / tau2)

    x0 = [v[-1], 0.01, 5.0, 0.02, 100.0]
    lb = [v[-1] - 0.1, 1e-4, 0.5, 1e-4, 20.0]
    ub = [v[-1] + 0.1, 0.2, 60.0, 0.2, 2000.0]
    sol = least_squares(lambda th: model(th) - v, x0, bounds=(lb, ub), x_scale=[0.01, 0.01, 5, 0.01, 100])
    rmse = float(np.sqrt(np.mean(sol.fun**2)))
    return sol.x, rmse


def identify_hppc(
    current: np.ndarray, voltage: np.ndarray, marks: list[dict], capacity_ah: float, dt: float = 1.0, z0: float = 1.0
) -> HPPCResult:
    soc = z0 - np.concatenate([[0.0], np.cumsum(current[:-1])]) * dt / (3600.0 * capacity_ah)

    ocv_soc, ocv_v = [z0], [voltage[marks[0]["rest_end"]]]
    levels, relax_soc, r0s, r1s, t1s, r2s, t2s, errs = [], [], [], [], [], [], [], []
    for m in marks:
        k0 = m["dis_start"]
        i_p = current[k0]
        r0 = (voltage[k0 - 1] - voltage[k0]) / i_p  # instantaneous step
        levels.append(soc[k0])
        r0s.append(r0)

        ks, ke = m["relax_start"], m["relax_end"]
        t_rel = (np.arange(ks, ke + 1) - ks) * dt
        i_before = current[ks - 1]
        t_load = (ks - m["cc_start"]) * dt
        (voc, r1, tau1, r2, tau2), rmse = _fit_relaxation(t_rel, voltage[ks : ke + 1], i_before, t_load)
        r1s.append(r1)
        t1s.append(tau1)
        r2s.append(r2)
        t2s.append(tau2)
        errs.append(rmse * 1e3)
        relax_soc.append(soc[ks])
        ocv_soc.append(soc[ke])
        ocv_v.append(voc)

    # extend the OCV table to 0 % by linear extrapolation of the last two points
    order = np.argsort(ocv_soc)
    soc_tab, v_tab = np.array(ocv_soc)[order], np.array(ocv_v)[order]
    slope = (v_tab[1] - v_tab[0]) / (soc_tab[1] - soc_tab[0])
    first = v_tab[0] - slope * soc_tab[0]
    soc_tab, v_tab = np.concatenate([[0.0], soc_tab]), np.concatenate([[first], v_tab])

    # R0 belongs to the pulse SOC, the RC branches to the SOC of their relaxation
    # (one step lower); map the RC values onto the pulse grid.
    lv = np.array(levels)
    o = np.argsort(lv)
    rs = np.array(relax_soc)
    ro = np.argsort(rs)
    on_grid = [np.interp(lv[o], rs[ro], np.array(tab)[ro]) for tab in (r1s, t1s, r2s, t2s)]
    params = CellParams(
        capacity_ah=capacity_ah,
        soc_grid=lv[o],
        r0=np.array(r0s)[o],
        r1=on_grid[0],
        tau1=on_grid[1],
        r2=on_grid[2],
        tau2=on_grid[3],
        ocv_soc=soc_tab,
        ocv_v=v_tab,
    )
    return HPPCResult(params, lv[o], np.array(errs)[o])
