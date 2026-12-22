"""SOC estimators: coulomb counting, EKF, UKF and an adaptive EKF with a resistance-scaling state.

All estimators run on the *identified* model, never on the true cell
parameters, and on sensor data with current-sensor bias and voltage noise.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .cell import CellParams


@dataclass
class Tuning:
    q_soc: float = 1e-4  # per step; tuned so the 3-sigma band covers the error (see README)
    q_v: float = 1e-4  # [V] per step, RC states
    q_k: float = 2e-4  # random walk of the resistance factor (adaptive EKF)
    r_v: float = 0.010  # [V] voltage noise + model error
    r_rel: float = 0.0  # model error as a share of the overvoltage R0 i + v1 + v2 (measured cells: about 0.2)
    p0_soc: float = 0.3
    p0_v: float = 0.01
    p0_k: float = 0.3
    q_c: float = 0.0  # random walk of the inverse capacity factor (capacity=True)
    p0_c: float = 0.3


def coulomb_counting(i_meas: np.ndarray, dt: float, z0: float, capacity_ah: float) -> np.ndarray:
    return z0 - np.concatenate([[0.0], np.cumsum(i_meas[:-1])]) * dt / (3600.0 * capacity_ah)


class _ECMFilter:
    """Shared model functions. State: [z, v1, v2], with adaptive=True [z, v1, v2, k] and with capacity=True also c.

    k scales R0, R1 and R2 together (resistance growth with ageing). c is the nominal capacity divided by the present
    capacity; it is only observable over a large change of SOC.
    """

    def __init__(
        self, p: CellParams, z0: float, dt: float, tuning: Tuning | None = None, adaptive=False, capacity=False
    ):
        if capacity and not adaptive:
            raise ValueError("capacity=True needs adaptive=True: a lower capacity comes with a higher resistance")
        self.p, self.dt, self.tu = p, dt, tuning or Tuning()
        self.adaptive, self.capacity = adaptive, capacity
        n = 3 + adaptive + capacity
        self.x = np.array([z0, 0.0, 0.0, 1.0, 1.0][:n])
        d = [self.tu.p0_soc, self.tu.p0_v, self.tu.p0_v, self.tu.p0_k, self.tu.p0_c][:n]
        self.P = np.diag(np.square(d))
        q = [self.tu.q_soc, self.tu.q_v, self.tu.q_v, self.tu.q_k, self.tu.q_c][:n]
        self.Q = np.diag(np.square(q))
        self.R = self.tu.r_v**2

    def f(self, x, i):
        z, v1, v2 = x[0], x[1], x[2]
        k = x[3] if self.adaptive else 1.0
        c = x[4] if self.capacity else 1.0
        _, r1, tau1, r2, tau2 = self.p.at(z)
        a1, a2 = np.exp(-self.dt / tau1), np.exp(-self.dt / tau2)
        head = [z - c * i * self.dt / (3600.0 * self.p.capacity_ah)]
        u = self.p.drive(i)
        head += [a1 * v1 + k * r1 * (1 - a1) * u, a2 * v2 + k * r2 * (1 - a2) * u]
        return np.array(head + list(x[3:]))

    def step(self, i_prev, i, v_meas):
        """Predict with the last current, then correct with the present one. Returns the innovation and its variance."""
        raise NotImplementedError

    def correct(self, i, v_meas):
        raise NotImplementedError

    def noise(self, i):
        """Variance of the voltage prediction error besides the state uncertainty."""
        if self.tu.r_rel == 0.0:
            return self.R
        k = self.x[3] if self.adaptive else 1.0
        return self.R + (self.tu.r_rel * (self.x[1] + self.x[2] + k * self.p.at(self.x[0])[0] * self.p.drive(i))) ** 2

    def h(self, x, i):
        k = x[3] if self.adaptive else 1.0
        return float(self.p.ocv(x[0]) - x[1] - x[2] - k * self.p.at(x[0])[0] * self.p.drive(i))


class EKF(_ECMFilter):
    def _jac_f(self, x, i):
        n = len(x)
        F = np.zeros((n, n))
        _, r1, tau1, r2, tau2 = self.p.at(x[0])
        a1, a2 = np.exp(-self.dt / tau1), np.exp(-self.dt / tau2)
        F[0, 0] = 1.0
        F[1, 1], F[2, 2] = a1, a2
        if self.adaptive:
            u = self.p.drive(i)
            F[1, 3] = r1 * (1 - a1) * u
            F[2, 3] = r2 * (1 - a2) * u
            F[3, 3] = 1.0
        if self.capacity:
            F[0, 4] = -i * self.dt / (3600.0 * self.p.capacity_ah)
            F[4, 4] = 1.0
        return F

    def _jac_h(self, x, i):
        H = np.zeros(len(x))
        H[0] = float(self.p.docv(x[0]))
        H[1] = H[2] = -1.0
        if self.adaptive:
            H[3] = -self.p.at(x[0])[0] * self.p.drive(i)
        return H

    def step(self, i_prev, i, v_meas):
        F = self._jac_f(self.x, i_prev)
        self.x = self.f(self.x, i_prev)
        self.P = F @ self.P @ F.T + self.Q
        return self.correct(i, v_meas)

    def correct(self, i, v_meas):
        """Measurement update alone, for example for the first sample."""
        H = self._jac_h(self.x, i)
        R = self.noise(i)
        S = float(H @ self.P @ H) + R
        K = self.P @ H / S
        y = v_meas - self.h(self.x, i)
        self.x = self.x + K * y
        I_KH = np.eye(len(self.x)) - np.outer(K, H)
        self.P = I_KH @ self.P @ I_KH.T + np.outer(K, K) * R
        self.x[0] = np.clip(self.x[0], -0.05, 1.05)
        return y, S


class UKF(_ECMFilter):
    def __init__(self, *a, alpha=0.5, beta=2.0, kappa=0.0, **kw):
        super().__init__(*a, **kw)
        n = len(self.x)
        self.lam = alpha**2 * (n + kappa) - n
        self.Wm = np.full(2 * n + 1, 0.5 / (n + self.lam))
        self.Wc = self.Wm.copy()
        self.Wm[0] = self.lam / (n + self.lam)
        self.Wc[0] = self.Wm[0] + 1 - alpha**2 + beta

    def _sigma(self):
        n = len(self.x)
        L = np.linalg.cholesky((n + self.lam) * (self.P + 1e-12 * np.eye(n)))
        return np.column_stack([self.x, self.x[:, None] + L, self.x[:, None] - L])

    def step(self, i_prev, i, v_meas):
        X = np.column_stack([self.f(c, i_prev) for c in self._sigma().T])
        self.x = X @ self.Wm
        D = X - self.x[:, None]
        self.P = (self.Wc * D) @ D.T + self.Q
        return self.correct(i, v_meas)

    def correct(self, i, v_meas):
        """Measurement update alone, for example for the first sample."""
        X = self._sigma()
        Z = np.array([self.h(c, i) for c in X.T])
        zm = float(Z @ self.Wm)
        S = float(self.Wc @ (Z - zm) ** 2) + self.noise(i)
        Pxz = (self.Wc * (X - self.x[:, None])) @ (Z - zm)
        K = Pxz / S
        y = v_meas - zm
        self.x = self.x + K * y
        self.P = self.P - np.outer(K, K) * S
        self.P = 0.5 * (self.P + self.P.T)
        self.x[0] = np.clip(self.x[0], -0.05, 1.05)
        return y, S


@dataclass
class Run:
    x: np.ndarray
    sd: np.ndarray
    innov: np.ndarray


def run(filt: _ECMFilter, i_meas: np.ndarray, v_meas: np.ndarray) -> Run:
    n = len(i_meas)
    xs = np.zeros((n, len(filt.x)))
    sd = np.zeros_like(xs)
    inn = np.zeros(n)
    # first sample: measurement update only
    for k in range(n):
        if k == 0:
            y = v_meas[0] - filt.h(filt.x, i_meas[0])
        else:
            y, _ = filt.step(i_meas[k - 1], i_meas[k], v_meas[k])
        xs[k], sd[k], inn[k] = filt.x, np.sqrt(np.diag(filt.P)), y
    return Run(xs, sd, inn)
