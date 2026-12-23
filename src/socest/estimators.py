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
    q_b: float = 0.0  # [A] per step, random walk of the current offset (offset=True)
    p0_b: float = 0.1  # [A] offset to expect from the current sensor
    k_sd: float = 0.0  # FadingErrorEKF: standard deviation of the resistance error
    e_sd: float = 0.0  # [V] FadingErrorEKF: standard deviation of the slow voltage error
    tau_error: float = 600.0  # [s] FadingErrorEKF: both errors are forgotten with this time constant
    sd_gain: float = 0.0  # relative error of current gain and capacity: carried in the covariance, never estimated


def coulomb_counting(i_meas: np.ndarray, dt: float, z0: float, capacity_ah: float) -> np.ndarray:
    return z0 - np.concatenate([[0.0], np.cumsum(i_meas[:-1])]) * dt / (3600.0 * capacity_ah)


class _ECMFilter:
    """Shared model functions. State: [z, v1, v2], with adaptive=True [z, v1, v2, k] and with capacity=True also c.
    With offset=True the last state is the offset b of the current sensor, so the model sees i - b.

    k scales R0, R1 and R2 together (resistance growth with ageing). c is the nominal capacity divided by the present
    capacity; it is only observable over a large change of SOC.
    """

    def __init__(
        self,
        p: CellParams,
        z0: float,
        dt: float,
        tuning: Tuning | None = None,
        adaptive=False,
        capacity=False,
        offset=False,
    ):
        if capacity and not adaptive:
            raise ValueError("capacity=True needs adaptive=True: a lower capacity comes with a higher resistance")
        self.p, self.dt, self.tu = p, dt, tuning or Tuning()
        self.adaptive, self.capacity = adaptive, capacity
        self.offset, tu = offset, self.tu
        n = 3 + adaptive + capacity
        self.x = np.array([z0, 0.0, 0.0, 1.0, 1.0][:n] + [0.0] * offset)
        d = [tu.p0_soc, tu.p0_v, tu.p0_v, tu.p0_k, tu.p0_c][:n] + [tu.p0_b] * offset
        self.P = np.diag(np.square(d))
        self.gain_cov = np.zeros(n + offset)  # covariance of the state error with the unknown gain error
        q = [tu.q_soc, tu.q_v, tu.q_v, tu.q_k, tu.q_c][:n] + [tu.q_b] * offset
        self.Q = np.diag(np.square(q))
        self.R = self.tu.r_v**2

    def f(self, x, i):
        z, v1, v2 = x[0], x[1], x[2]
        k = x[3] if self.adaptive else 1.0
        c = x[4] if self.capacity else 1.0
        i = self.true_current(x, i)
        _, r1, tau1, r2, tau2 = self.p.at(z)
        a1, a2 = np.exp(-self.dt / tau1), np.exp(-self.dt / tau2)
        head = [z - c * i * self.dt / (3600.0 * self.p.capacity_ah)]
        u = self.p.drive(i)
        head += [a1 * v1 + k * r1 * (1 - a1) * u, a2 * v2 + k * r2 * (1 - a2) * u]
        return np.array(head + list(x[3:]))

    def true_current(self, x, i):
        return i - x[-1] if self.offset else i

    def slope(self, i):
        """Derivative of the load-dependent current term."""
        return float(self.p.drive(i + 1e-4) - self.p.drive(i - 1e-4)) / 2e-4

    def step(self, i_prev, i, v_meas):
        """Predict with the last current, then correct with the present one. Returns the innovation and its variance."""
        raise NotImplementedError

    def correct(self, i, v_meas):
        raise NotImplementedError

    def noise(self, i):
        """Variance of the voltage prediction error besides the state uncertainty."""
        if self.tu.r_rel == 0.0:
            return self.R
        k, i = (self.x[3] if self.adaptive else 1.0), self.true_current(self.x, i)
        return self.R + (self.tu.r_rel * (self.x[1] + self.x[2] + k * self.p.at(self.x[0])[0] * self.p.drive(i))) ** 2

    def h(self, x, i):
        k, i = (x[3] if self.adaptive else 1.0), self.true_current(x, i)
        return float(self.p.ocv(x[0]) - x[1] - x[2] - k * self.p.at(x[0])[0] * self.p.drive(i))


class EKF(_ECMFilter):
    def _jac_f(self, x, i):
        n, i = len(x), self.true_current(x, i)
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
        if self.offset:
            k, c, s = (x[3] if self.adaptive else 1.0), (x[4] if self.capacity else 1.0), self.slope(i)
            F[0, -1] = c * self.dt / (3600.0 * self.p.capacity_ah)
            F[1, -1], F[2, -1], F[-1, -1] = -k * r1 * (1 - a1) * s, -k * r2 * (1 - a2) * s, 1.0
        return F

    def _jac_h(self, x, i):
        H, i = np.zeros(len(x)), self.true_current(x, i)
        H[0] = float(self.p.docv(x[0]))
        H[1] = H[2] = -1.0
        if self.adaptive:
            H[3] = -self.p.at(x[0])[0] * self.p.drive(i)
        if self.offset:
            H[-1] = (x[3] if self.adaptive else 1.0) * self.p.at(x[0])[0] * self.slope(i)
        return H

    def step(self, i_prev, i, v_meas):
        F = self._jac_f(self.x, i_prev)
        self.x = self.f(self.x, i_prev)
        self.P = F @ self.P @ F.T + self.Q
        if self.tu.sd_gain:  # Schmidt-Kalman: x_next depends on the gain error g through the counted charge
            g = np.zeros(len(self.x))
            g[0] = -i_prev * self.dt / (3600.0 * self.p.capacity_ah)
            c = F @ self.gain_cov
            self.P += np.outer(c, g) + np.outer(g, c) + self.tu.sd_gain**2 * np.outer(g, g)
            self.gain_cov = c + self.tu.sd_gain**2 * g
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
        self.gain_cov = I_KH @ self.gain_cov
        self.x[0] = np.clip(self.x[0], -0.05, 1.05)
        return y, S


class FadingErrorEKF(EKF):
    """EKF with a current offset and two model errors that fade away. State: [z, v1, v2, k, e, b].

    k scales the resistances and returns to 1. e is a slow voltage error (OCV, hysteresis, diffusion) and returns to 0.
    A filter that puts all model error into white voltage noise trusts many samples in a row too much, because in
    reality the error of one second is nearly the error of the next.
    """

    def __init__(self, p: CellParams, z0: float, dt: float, tuning: Tuning | None = None, **_):
        super().__init__(p, z0, dt, tuning, adaptive=True, offset=True)
        tu = self.tu
        self.keep = float(np.exp(-dt / tu.tau_error))
        self.x = np.array([z0, 0.0, 0.0, 1.0, 0.0, 0.0])
        self.P = np.diag(np.square([tu.p0_soc, tu.p0_v, tu.p0_v, tu.k_sd, tu.e_sd, tu.p0_b]))
        lost = np.sqrt(1 - self.keep**2)  # keeps both variances at their start value when nothing is measured
        self.Q = np.diag(np.square([tu.q_soc, tu.q_v, tu.q_v, tu.k_sd * lost, tu.e_sd * lost, tu.q_b]))
        self.gain_cov = np.zeros(6)

    def f(self, x, i):
        out = super().f(x, i)
        out[3], out[4] = 1 + self.keep * (x[3] - 1), self.keep * x[4]
        return out

    def _jac_f(self, x, i):
        F = super()._jac_f(x, i)
        F[3, 3] = F[4, 4] = self.keep
        return F

    def h(self, x, i):
        return super().h(x, i) + float(x[4])

    def _jac_h(self, x, i):
        H = super()._jac_h(x, i)
        H[4] = 1.0
        return H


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
