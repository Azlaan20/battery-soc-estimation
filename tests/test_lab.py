"""Readers, identification and estimators on measured data (extract of the LG dataset) and on made-up files."""

from pathlib import Path

import numpy as np
import pytest
from scipy.io import savemat

from socest import EKF, UKF, CellParams, Tuning, simulate
from socest.ageing import charge_between, identify_constant_current, update_capacity, with_capacity
from socest.datasets import CellRecord, LGArchive, OxfordDataset, resample
from socest.datasets.lg import read_meas
from socest.identify_lab import identify_pulses, ocv_from_slow_cycle, to_params
from socest.lab import SensorFault, open_loop_voltage, run_lab, soc_metrics
from socest.thermal import ThermalModel

FIXTURE = Path(__file__).parent / "fixtures" / "lg_25degC_extract.zip"
SETTINGS = Tuning(r_v=0.4, r_rel=3.0, q_soc=2.5e-4)
GRID = np.array([0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.96])


@pytest.fixture(scope="module")
def lg():
    return LGArchive(FIXTURE)


@pytest.fixture(scope="module")
def cell25(lg):
    soc, ocv, info = ocv_from_slow_cycle(lg.load(25, "C20DisCh", 10.0))
    levels = identify_pulses(lg.load(25, "HPPC", 0.5), soc, ocv, info["discharge_ah"])
    return to_params(levels, GRID, soc, ocv, info["discharge_ah"]), levels


def record(current, voltage, dt=1.0, temperature=25.0, name="made up"):
    n = len(current)
    ah = np.concatenate([[0.0], np.cumsum(current[:-1])]) * dt / 3600
    return CellRecord(name, dt * np.arange(n), current, voltage, np.full(n, temperature), ah)


# ---------------------------------------------------------------- reading


def test_resampling_keeps_the_charge_at_a_changing_rate():
    rng = np.random.default_rng(0)
    t = np.cumsum(rng.choice([0.1, 1.0, 5.0], 4000))
    i = np.sin(t / 50) + 0.5
    q = np.concatenate([[0.0], np.cumsum(np.diff(t) * (i[1:] + i[:-1]) / 2)]) / 3600
    r = resample("x", t, i, 3.7 + 0 * t, 25 + 0 * t, q, dt=2.0)
    assert np.sum(r.current) * r.dt / 3600 == pytest.approx(np.interp(r.t[-1] + r.dt, t - t[0], q), rel=1e-9)
    assert np.allclose(np.diff(r.t), 2.0)


def test_resampling_drops_bad_rows_and_refuses_gaps():
    t = np.arange(100.0)
    v = np.full(100, 3.7)
    v[10] = np.nan
    assert np.all(np.isfinite(resample("x", t, 0 * t, v, 0 * t + 25, 0 * t).voltage))
    t[50:] += 500
    with pytest.raises(ValueError, match="gap"):
        resample("x", t, 0 * t, v, 0 * t, 0 * t)
    with pytest.raises(ValueError, match="fewer than two"):
        resample("x", t[:1], t[:1], t[:1], t[:1], t[:1])


def test_lg_signs_and_charge(lg):
    r = lg.load(25, "UDDS")
    assert lg.tests(25) == ["C20DisCh", "HPPC", "UDDS"]
    assert r.current.max() > 5 and r.current.min() < -2  # discharge positive, braking charges
    assert np.sum(r.current) / 3600 == pytest.approx(r.discharged_ah[-1], abs=0.005)
    assert np.corrcoef(r.current, r.voltage)[0, 1] < -0.5  # the voltage falls under load


def test_lg_errors_name_the_problem(lg, tmp_path):
    with pytest.raises(KeyError, match="available"):
        lg.load(25, "US06")
    with pytest.raises(FileNotFoundError, match="download"):
        LGArchive(tmp_path / "missing.zip")
    with pytest.raises(ValueError, match="unreadable"):
        read_meas(b"not a mat file" * 50, "x")


def oxford_file(path, gap=False):
    """Same layout as the published file, with made-up numbers (the real file is under ODbL and not part of the repository)."""
    p = CellParams(capacity_ah=0.74)

    def test(i, z0, name):
        n = int(0.98 * 0.74 * 3600 / abs(i))
        _, _, _, v = simulate(p, np.full(n, i), 1.0, z0)
        t = np.arange(n) / 86400
        if gap and name == "OCVdc":
            t[n // 2 :] += 1.0
        return {"t": 735000 + t, "v": v, "q": -1000 * np.arange(n) * i / 3600, "T": np.full(n, 40.0)}

    c = {
        k: test(i, z, k)
        for k, i, z in (("C1ch", -0.74, 0.01), ("C1dc", 0.74, 1.0), ("OCVch", -0.04, 0.01), ("OCVdc", 0.04, 1.0))
    }
    savemat(path, {"Cell1": {"cyc0000": c, "cyc0100": c}})
    return path


def test_oxford_reader(tmp_path):
    d = OxfordDataset(oxford_file(tmp_path / "o.mat"))
    assert d.cells == [1] and d.checkups(1) == [0, 100]
    r = d.load(1, 100, "C1dc")
    assert r.current[0] == pytest.approx(0.74, rel=1e-3) and r.dt == 1.0
    assert d.capacity_ah(1, 0) == pytest.approx(0.98 * 0.74, rel=1e-3)
    assert d.load(1, 0, "OCVch").current[0] < 0
    with pytest.raises(KeyError):
        d.load(1, 200, "C1dc")
    with pytest.raises(ValueError, match="gap"):
        OxfordDataset(oxford_file(tmp_path / "gap.mat", gap=True)).load(1, 0, "OCVdc")
    with pytest.raises(FileNotFoundError):
        OxfordDataset(tmp_path / "missing.mat")


# ---------------------------------------------------------------- identification


def test_pulse_identification_recovers_a_known_cell():
    n = 11
    p = CellParams(
        tau1=np.full(n, 12.0), tau2=np.full(n, 250.0), r0=np.full(n, 0.03), r1=np.full(n, 0.012), r2=np.full(n, 0.02)
    )
    parts = []
    for _ in range(5):
        for c in (3.0, 6.0):
            parts += [np.full(20, c), np.zeros(80), np.full(20, -c / 2), np.zeros(1200)]
        parts += [np.full(1440, 1.5), np.zeros(7200)]
    i = np.concatenate([np.zeros(60), *parts])
    _, _, _, v = simulate(p, i, 0.5, 1.0)
    z = np.linspace(0, 1, 201)
    levels = identify_pulses(record(i, v, 0.5), z, p.ocv(z), p.capacity_ah)
    assert len(levels) == 5
    assert (levels[0].tau1, levels[0].tau2) == (12.0, 250.0)
    for q in levels:
        assert q.r0 == pytest.approx(0.03, rel=0.02)
        assert q.r1 == pytest.approx(0.012, rel=0.1)
        assert q.r2 == pytest.approx(0.02, rel=0.1)


def test_measured_cell_has_plausible_parameters(cell25):
    p, levels = cell25
    assert 2.7 < p.capacity_ah < 2.9
    assert np.all(np.diff(p.ocv_v) > 0) and p.ocv(0.5) == pytest.approx(3.65, abs=0.1)
    middle = [q for q in levels if 0.2 < q.soc < 0.95]
    assert len(middle) >= 7
    assert all(0.015 < q.r0 < 0.030 and q.rmse_mv < 8 for q in middle)


def test_model_predicts_a_cycle_it_was_not_fitted_to(lg, cell25):
    r = lg.load(25, "UDDS")
    e = r.voltage - open_loop_voltage(r, r.soc(cell25[0].capacity_ah), cell25[0])
    assert np.sqrt(np.mean(e**2)) < 0.012


def test_identification_refuses_unsuitable_data():
    flat = record(np.zeros(5000), np.full(5000, 3.7))
    with pytest.raises(ValueError):
        ocv_from_slow_cycle(flat)
    with pytest.raises(ValueError):
        identify_pulses(flat, np.array([0, 1]), np.array([3.0, 4.2]), 3.0)


def test_thermal_model_interpolates_and_survives_saving():
    warm, cold = CellParams(), CellParams().aged(0.0, 3.0)  # four times the resistance
    m = ThermalModel(np.array([0.0, 20.0]), [cold, warm])
    assert m.at(10.0).r0[3] == pytest.approx(2 * warm.r0[3])  # geometric mean
    assert np.allclose(m.at(-30.0).r0, cold.r0) and np.allclose(m.at(60.0).r1, warm.r1)
    again = ThermalModel.from_dict(m.to_dict())
    assert np.allclose(again.at(7.0).r2, m.at(7.0).r2)
    with pytest.raises(ValueError):
        ThermalModel(np.array([20.0, 0.0]), [cold, warm])


# ---------------------------------------------------------------- estimation


@pytest.mark.parametrize("cls", [EKF, UKF])
def test_measured_cycle_from_a_wrong_start(lg, cell25, cls):
    p, _ = cell25
    r = lg.load(25, "UDDS")
    seen = SensorFault(current_bias=0.1, voltage_noise=0.002, voltage_lsb=0.001).apply(r)
    out = run_lab(cls(p, 0.7, r.dt, SETTINGS), seen)
    m = soc_metrics(r.t, out.soc, r.soc(p.capacity_ah), out.soc_sd)
    assert out.valid.all()
    assert m["rmse_pp"] < 2.0 and m["time_to_stay_within_5pp_s"] < 600
    assert m["coverage95"] > 0.9


def test_online_capacity_needs_a_large_change_of_soc():
    p = CellParams()
    rng = np.random.default_rng(1)
    i = np.repeat(rng.uniform(-1.5, 6.0, 1500), 5)[:4200]
    true = with_capacity(p, 0.85 * p.capacity_ah)
    _, _, _, v = simulate(true, i, 1.0, 0.95)
    f = EKF(p, 0.95, 1.0, Tuning(r_v=0.005, q_soc=1e-5, p0_soc=0.02), adaptive=True, capacity=True)
    before = f.P[4, 4]
    out = run_lab(f, record(i, v))
    assert 1 / out.x[-1, 4] == pytest.approx(0.85, abs=0.02)
    assert f.P[4, 4] < 0.01 * before
    with pytest.raises(ValueError, match="adaptive"):
        EKF(p, 0.9, 1.0, capacity=True)


def test_constant_current_cannot_separate_resistance_and_soc():
    """A known weakness, see docs/EVALUATION.md: with an ageing OCV curve the resistance factor absorbs the difference."""
    p = CellParams()
    i = np.full(3000, 2.0)
    _, _, _, v = simulate(p, i, 1.0, 1.0)
    seen = record(i, v - 0.02)  # 20 mV difference that is no resistance
    ref = 1.0 - np.arange(3000) * 2.0 / 3600 / p.capacity_ah
    tuning = Tuning(r_v=0.03, q_soc=1e-5)
    fixed = run_lab(EKF(p, 1.0, 1.0, tuning), seen)
    online = run_lab(EKF(p, 1.0, 1.0, tuning, adaptive=True), seen)
    assert online.x[-1, 3] > 1.1  # wrong: the resistance did not change
    assert abs(fixed.soc[-1] - ref[-1]) < 0.05


def test_capacity_update_and_constant_current_model(tmp_path):
    d = OxfordDataset(oxford_file(tmp_path / "o.mat"))
    slow, load, charge = d.load(1, 0, "OCVdc"), d.load(1, 0, "C1dc"), d.load(1, 0, "OCVch")
    small = CellRecord("small", slow.t, slow.current, slow.voltage, slow.temperature, 0.8 * slow.discharged_ah)
    assert update_capacity(slow, small, 0.74, 4.0, 3.5) == pytest.approx(0.8 * 0.74, rel=1e-6)
    with pytest.raises(ValueError, match="does not cover"):
        charge_between(slow, 4.5, 3.5)
    p = identify_constant_current(load, slow, charge)
    out = run_lab(EKF(p, 0.8, 1.0, SETTINGS), load)
    assert soc_metrics(load.t, out.soc, load.soc(p.capacity_ah))["rmse_pp"] < 1.5


def test_metrics_and_faults():
    t = np.arange(1000.0)
    ref = np.linspace(1, 0.5, 1000)
    m = soc_metrics(t, ref + np.where(t < 100, 0.2, 0.01), ref, np.full(1000, 0.01))
    assert m["rmse_pp"] == pytest.approx(1.0) and m["max_pp"] == pytest.approx(1.0)
    assert m["time_to_stay_within_5pp_s"] == 100 and m["coverage95"] == 1.0
    assert soc_metrics(t, ref + 0.2, ref)["time_to_stay_within_5pp_s"] == np.inf
    r = record(np.ones(10), np.full(10, 3.70049))
    s = SensorFault(current_bias=0.1, current_gain=2.0, voltage_lsb=0.001, temperature_bias=5).apply(r)
    assert np.allclose(s.current, 2.1) and np.allclose(s.voltage, 3.7) and np.allclose(s.temperature, 30)
    with pytest.raises(ValueError, match="step"):
        run_lab(EKF(CellParams(), 0.5, 2.0), r)
