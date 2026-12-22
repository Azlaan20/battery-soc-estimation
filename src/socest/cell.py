"""Second-order (2RC) equivalent-circuit model of a Li-ion cell.

    V = OCV(z) - v1 - v2 - R0 * i          (i > 0 = discharge)
    dz/dt  = -eta * i / (3600 * Q)
    dv1/dt = -v1 / (R1 C1) + i / C1
    dv2/dt = -v2 / (R2 C2) + i / C2

Parameters may depend on SOC; they are given as tables on an SOC grid and
interpolated. The "true" cell used in simulations has a few deliberately
nonlinear features (SOC-dependent R0 and time constants) that the identified
model only captures approximately.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
from scipy.interpolate import PchipInterpolator

# open-circuit voltage of a generic NMC/graphite cell
OCV_SOC = np.array([0.0, 0.02, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95, 1.0])
OCV_V = np.array([3.00, 3.22, 3.36, 3.46, 3.57, 3.63, 3.68, 3.74, 3.82, 3.91, 3.99, 4.08, 4.13, 4.19])


@dataclass
class CellParams:
    capacity_ah: float = 3.0
    eta: float = 1.0  # coulombic efficiency
    soc_grid: np.ndarray = field(default_factory=lambda: np.linspace(0.0, 1.0, 11))
    r0: np.ndarray = field(default_factory=lambda: 0.022 + 0.018 * (1 - np.linspace(0, 1, 11)) ** 4)
    r1: np.ndarray = field(default_factory=lambda: 0.011 + 0.006 * (1 - np.linspace(0, 1, 11)) ** 3)
    tau1: np.ndarray = field(default_factory=lambda: np.full(11, 9.0))
    r2: np.ndarray = field(default_factory=lambda: 0.016 + 0.012 * (1 - np.linspace(0, 1, 11)) ** 2)
    tau2: np.ndarray = field(default_factory=lambda: 180.0 - 60.0 * np.linspace(0, 1, 11))
    ocv_soc: np.ndarray = field(default_factory=lambda: OCV_SOC.copy())
    ocv_v: np.ndarray = field(default_factory=lambda: OCV_V.copy())
    i0: float = float("inf")  # [A] current above which the resistances fall. Infinite: no load dependence

    def __post_init__(self):
        self._ocv = PchipInterpolator(self.ocv_soc, self.ocv_v, extrapolate=True)
        self._docv = self._ocv.derivative()

    def ocv(self, z):
        return self._ocv(np.clip(z, 0.0, 1.0))

    def docv(self, z):
        return self._docv(np.clip(z, 0.0, 1.0))

    def at(self, z):
        """(R0, R1, tau1, R2, tau2) at SOC z (linear interpolation, clamped)."""
        g = self.soc_grid
        zc = np.clip(z, g[0], g[-1])
        return tuple(np.interp(zc, g, tab) for tab in (self.r0, self.r1, self.tau1, self.r2, self.tau2))

    def drive(self, i):
        """Current as the resistances see it: i0 asinh(i / i0), so a resistance R acts like R asinh(x) / x at x = i / i0.

        This is the shape of the Butler-Volmer equation with symmetric transfer coefficients. For small currents it is i.
        """
        return i if np.isinf(self.i0) else self.i0 * np.arcsinh(i / self.i0)

    def aged(self, capacity_fade=0.10, resistance_growth=0.5) -> CellParams:
        """End-of-first-life style cell: less capacity, higher resistances."""
        k = 1.0 + resistance_growth
        return replace(
            self, capacity_ah=self.capacity_ah * (1 - capacity_fade), r0=self.r0 * k, r1=self.r1 * k, r2=self.r2 * k
        )


def step(p: CellParams, z, v1, v2, i, dt):
    """Exact discretisation of the RC branches for a zero-order-hold current."""
    _, r1, tau1, r2, tau2 = p.at(z)
    a1, a2 = np.exp(-dt / tau1), np.exp(-dt / tau2)
    u = p.drive(i)
    z_new = z - p.eta * i * dt / (3600.0 * p.capacity_ah)
    v1_new = a1 * v1 + r1 * (1 - a1) * u
    v2_new = a2 * v2 + r2 * (1 - a2) * u
    return z_new, v1_new, v2_new


def terminal_voltage(p: CellParams, z, v1, v2, i):
    r0 = p.at(z)[0]
    return p.ocv(z) - v1 - v2 - r0 * p.drive(i)


def simulate(p: CellParams, current: np.ndarray, dt: float, z0: float):
    """Return (soc, v1, v2, voltage) arrays for a current profile."""
    n = len(current)
    z = np.empty(n)
    v1 = np.empty(n)
    v2 = np.empty(n)
    v = np.empty(n)
    zk, a, b = z0, 0.0, 0.0
    for k in range(n):
        z[k], v1[k], v2[k] = zk, a, b
        v[k] = terminal_voltage(p, zk, a, b, current[k])
        zk, a, b = step(p, zk, a, b, current[k], dt)
    return z, v1, v2, v
