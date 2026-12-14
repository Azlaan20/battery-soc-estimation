import numpy as np
import pytest

from socest import (
    EKF,
    UKF,
    CellParams,
    Tuning,
    coulomb_counting,
    drive_cycle_current,
    hppc_profile,
    identify_hppc,
    measure,
    run,
    simulate,
)
from socest.cell import step

CELL = CellParams()


@pytest.fixture(scope="module")
def identified():
    i, marks = hppc_profile(CELL.capacity_ah)
    _, _, _, v = simulate(CELL, i, 1.0, 1.0)
    _, v_m = measure(i, v, seed=0)
    return identify_hppc(i, v_m, marks, CELL.capacity_ah).params


@pytest.fixture(scope="module")
def drive():
    t, _, i = drive_cycle_current(CELL.capacity_ah, duration_s=5400.0)
    return t, i


def test_ocv_is_monotonic():
    z = np.linspace(0, 1, 500)
    assert np.all(np.diff(CELL.ocv(z)) > 0)


def test_coulomb_counting_matches_model_soc():
    i = np.full(3600, CELL.capacity_ah)            # 1 C for one hour
    z, *_ = simulate(CELL, i, 1.0, 1.0)
    assert z[-1] == pytest.approx(1.0 - 3599 / 3600, abs=1e-9)
    assert coulomb_counting(i, 1.0, 1.0, CELL.capacity_ah)[-1] == pytest.approx(z[-1])


def test_rc_branch_reaches_steady_state():
    _z, v1, v2 = 0.5, 0.0, 0.0
    for _ in range(3000):
        _z, v1, v2 = step(CELL, 0.5, v1, v2, 1.0, 1.0)
    _, r1, _, r2, _ = CELL.at(0.5)
    assert v1 == pytest.approx(r1, rel=1e-6) and v2 == pytest.approx(r2, rel=1e-3)


def test_identification_recovers_parameters(identified):
    for z in (0.3, 0.6, 0.9):
        true = CELL.at(z)
        est = identified.at(z)
        assert est[0] == pytest.approx(true[0], rel=0.08)          # R0
        assert est[3] == pytest.approx(true[3], rel=0.10)          # R2
        assert est[4] == pytest.approx(true[4], rel=0.10)          # tau2
    zz = np.linspace(0.15, 0.95, 50)
    assert np.max(np.abs(identified.ocv(zz) - CELL.ocv(zz))) < 0.01


@pytest.mark.parametrize("cls", [EKF, UKF])
def test_filter_recovers_from_wrong_initial_soc(identified, drive, cls):
    t, i = drive
    z, _, _, v = simulate(CELL, i, 1.0, 0.9)
    i_m, v_m = measure(i, v, seed=3)
    r = run(cls(identified, 0.5, 1.0), i_m, v_m)
    err = r.x[:, 0] - z
    assert np.sqrt(np.mean(err[t > 600] ** 2)) < 0.005
    assert np.mean(np.abs(err[t > 600]) <= 3 * r.sd[t > 600, 0]) > 0.95


def test_adaptive_ekf_tracks_resistance_growth(identified, drive):
    t, i = drive
    aged = CELL.aged(capacity_fade=0.0, resistance_growth=0.5)
    z, _, _, v = simulate(aged, i, 1.0, 0.9)
    i_m, v_m = measure(i, v, seed=4)
    plain = run(EKF(identified, 0.9, 1.0), i_m, v_m)
    adaptive = run(EKF(identified, 0.9, 1.0, Tuning(), adaptive=True), i_m, v_m)
    assert adaptive.x[-1, 3] == pytest.approx(1.5, abs=0.08)
    m = t > 600
    rmse = lambda r: np.sqrt(np.mean((r.x[m, 0] - z[m]) ** 2))
    assert rmse(adaptive) < 0.5 * rmse(plain)
