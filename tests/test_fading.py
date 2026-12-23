"""The filter with fading model errors and the reader of the Turnigy files, on made-up data."""

import numpy as np
import pytest

from socest import EKF, CellParams, FadingErrorEKF, Tuning, simulate
from socest.datasets import TurnigyArchive
from socest.estimators import run

TU = Tuning(r_v=0.02, k_sd=0.4, e_sd=0.015, sd_gain=0.02)


def drive(n=3000):
    i = 2.0 + 2.0 * np.sin(np.arange(n) / 40) * (np.arange(n) % 300 < 200)
    z, _, _, v = simulate(CellParams(), i, 1.0, 0.9)
    return i, z, v


def test_without_model_errors_it_is_the_ekf_with_offset():
    i, _, v = drive(400)
    tu = Tuning(sd_gain=0.02)
    a = run(EKF(CellParams(), 0.7, 1.0, tu, offset=True), i, v)
    b = run(FadingErrorEKF(CellParams(), 0.7, 1.0, tu), i, v)
    np.testing.assert_allclose(b.x[:, [0, 1, 2, 5]], a.x, atol=1e-9)
    np.testing.assert_allclose(b.sd[:, 0], a.sd[:, 0], atol=1e-9)


def test_jacobians_match_differences():
    f = FadingErrorEKF(CellParams(), 0.6, 1.0, TU)
    x, i, d = np.array([0.6, 0.02, 0.03, 1.2, 0.01, 0.05]), 3.0, 1e-6
    steps = np.eye(6) * d
    h = np.array([(f.h(x + s, i) - f.h(x - s, i)) / (2 * d) for s in steps])
    np.testing.assert_allclose(f._jac_h(x, i)[1:], h[1:], atol=1e-6)
    F = np.array([(f.f(x + s, i) - f.f(x - s, i)) / (2 * d) for s in steps]).T
    np.testing.assert_allclose(f._jac_f(x, i)[:, 1:], F[:, 1:], atol=1e-6)


def test_model_errors_fade_back_and_keep_their_variance():
    f = FadingErrorEKF(CellParams(), 0.6, 1.0, TU)
    f.x[3], f.x[4] = 1.5, 0.02
    x, P = f.x, f.P
    for _ in range(600):
        F = f._jac_f(x, 0.0)
        x, P = f.f(x, 0.0), F @ P @ F.T + f.Q
    assert x[3] - 1 == pytest.approx(0.5 / np.e, rel=1e-3) and x[4] == pytest.approx(0.02 / np.e, rel=1e-3)
    assert P[3, 3] == pytest.approx(0.4**2) and P[4, 4] == pytest.approx(0.015**2)


def test_wrong_resistance_and_wrong_start():
    i, z, v = drive()
    p = CellParams()
    p.r0, p.r1, p.r2 = 1.4 * p.r0, 1.4 * p.r1, 1.4 * p.r2
    r = run(FadingErrorEKF(p, 0.6, 1.0, TU), i, v)
    e = np.abs(r.x[:, 0] - z)[1000:]
    assert e.max() < 0.05 and np.mean(e < 1.96 * r.sd[1000:, 0]) > 0.9


def test_turnigy_names(tmp_path):
    for n in (
        "04-19-19_04.10_778_UDDS_25degC_Turnigy_Graphene.mat",
        "04-19-19_15.19_780_UDDS_25degC_Turnigy_Graphene.mat",
        "06-01-19_01.00_860_US06_-10degC_Turnigy_Graphene.mat",
        "notes.txt",
    ):
        (tmp_path / n).write_bytes(b"")
    a = TurnigyArchive(tmp_path)
    assert a.tests(25) == ["UDDS"] and a._files[(25, "UDDS")].startswith("04-19-19_15.19") and a.tests(-10) == ["US06"]
    with pytest.raises(KeyError):
        a.load(0, "US06")
    with pytest.raises(FileNotFoundError, match="download_data"):
        TurnigyArchive(tmp_path / "none")
