"""Readers, identification and estimators on measured data (extract of the LG dataset) and on made-up files."""

import io
import zipfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from scipy.io import savemat

from socest import EKF, UKF, CellParams, Tuning, simulate
from socest.ageing import charge_between, identify_constant_current, update_capacity, with_capacity
from socest.datasets import CellRecord, LGArchive, OxfordDataset, PanasonicArchive, resample
from socest.datasets.lg import read_meas
from socest.identify_lab import identify_pulses, ocv_from_slow_cycle, refine_on_cycles, to_params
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


# ---------------------------------------------------------------- load-dependent resistance (second protocol)


def load_cell(i0=4.0):
    n = 11
    tab = {"tau1": 12.0, "tau2": 250.0, "r0": 0.05, "r1": 0.03, "r2": 0.03}
    return CellParams(**{k: np.full(n, x) for k, x in tab.items()}, i0=i0)


def test_drive_is_linear_for_small_and_flat_for_large_currents():
    p = load_cell(4.0)
    assert CellParams().drive(7.0) == 7.0
    assert p.drive(0.01) == pytest.approx(0.01, rel=1e-4)
    assert p.drive(-8.0) == -p.drive(8.0) and p.drive(16.0) < 0.6 * 16.0


def test_pulses_of_different_size_reveal_the_load_dependence():
    p = load_cell(4.0)
    parts = []
    for _ in range(4):
        for c in (0.5, 2.0, 6.0, 12.0):
            parts += [np.full(20, c), np.zeros(600)]
        parts += [np.full(1440, 1.5), np.zeros(7200)]
    i = np.concatenate([np.zeros(60), *parts])
    _, _, _, v = simulate(p, i, 0.5, 1.0)
    v[2000:2060] = np.nan  # a hole in the log must not matter
    z = np.linspace(0, 1, 201)
    levels = identify_pulses(record(i, v, 0.5), z, p.ocv(z), p.capacity_ah, i0_grid=(2.0, 4.0, 8.0, np.inf))
    assert {q.i0 for q in levels} == {4.0} and levels[1].r0 == pytest.approx(0.05, rel=0.03)
    assert to_params(levels, np.array([0.3, 0.9]), z, p.ocv(z), p.capacity_ah).i0 == 4.0


def test_joint_fit_corrects_the_resistances_of_a_cell_that_warms_up():
    cold, warm = load_cell(3.0), load_cell(9.0)
    cold = replace(cold, r0=3 * cold.r0)
    true = ThermalModel(np.array([-20.0, 0.0]), [cold, warm])
    i = np.repeat(np.random.default_rng(3).uniform(-1.0, 7.0, 600), 5)
    n = len(i)
    recs = []
    for t0 in (-20.0, -8.0):
        r = record(i, np.zeros(n))
        r.temperature = t0 + np.linspace(0, 12, n)
        r.voltage = open_loop_voltage(r, r.soc(cold.capacity_ah), true)
        recs.append(r)
    wrong = [replace(p, r0=p.r0 / 1.3, i0=np.inf) for p in (cold, warm)]
    start = ThermalModel(true.temperatures, wrong)
    fitted, info = refine_on_cycles(start, recs, [cold.capacity_ah] * 2)

    def rmse(m):
        return np.sqrt(np.mean([(r.voltage - open_loop_voltage(r, r.soc(cold.capacity_ah), m)) ** 2 for r in recs]))

    assert rmse(fitted) < 0.006 < 0.25 * rmse(start)
    assert info["i0"][0] < info["i0"][1]


def test_discharge_branch_as_open_circuit_voltage(lg):
    r = lg.load(25, "C20DisCh", 10.0)
    _, mean, info = ocv_from_slow_cycle(r)
    _, low, _ = ocv_from_slow_cycle(r, discharge_share=1.0)
    assert np.median(mean - low) == pytest.approx(info["half_gap_mv"] / 1e3, rel=0.2)


@pytest.mark.parametrize("cls", [EKF, UKF])
def test_filters_use_the_load_dependence(cls):
    p = load_cell(4.0)
    i = np.repeat(np.random.default_rng(4).uniform(-1.0, 8.0, 500), 5)
    _, _, _, v = simulate(p, i, 1.0, 1.0)
    seen = record(i, v)
    ref = seen.soc(p.capacity_ah)
    good = soc_metrics(seen.t, run_lab(cls(p, 0.8, 1.0, SETTINGS), seen).soc, ref)["rmse_pp"]
    linear = replace(p, i0=np.inf)
    assert good < 1.0 < soc_metrics(seen.t, run_lab(cls(linear, 0.8, 1.0, SETTINGS), seen).soc, ref)["rmse_pp"]


def test_jacobians_with_load_dependence_match_differences():
    f = EKF(load_cell(4.0), 0.6, 1.0, SETTINGS, adaptive=True)
    x, i, h = np.array([0.55, 0.02, 0.03, 1.1]), 9.0, 1e-6
    f.x = x.copy()
    F, H = f._jac_f(x, i), f._jac_h(x, i)
    for k in range(4):
        d = np.eye(4)[k] * h
        assert np.allclose(F[1:3, k], ((f.f(x + d, i) - f.f(x - d, i)) / (2 * h))[1:3], atol=1e-6)
        if k:  # the slope over SOC neglects the change of the resistance
            assert H[k] == pytest.approx(float(f.h(x + d, i) - f.h(x - d, i)) / (2 * h), rel=1e-5)


def test_thermal_model_keeps_the_load_dependence():
    m = ThermalModel(np.array([0.0, 20.0]), [load_cell(2.0), load_cell(8.0)])
    assert m.at(10.0).i0 == pytest.approx(4.0)
    assert ThermalModel.from_dict(m.to_dict()).at(10.0).i0 == pytest.approx(4.0)


def panasonic_zip(path, stamp="3/11/2017 8:00:00 AM", leak=0.0):
    """Made-up numbers in the layout of the published archive: pulses and discharge steps in two files."""

    def mat(start, t, i, ah):
        t, i = np.array(t, float), np.array(i, float)
        cols = {"Time": t, "Current": i, "Voltage": 3.9 + 0.02 * i, "Ah": np.array(ah, float)}
        b = io.BytesIO()
        savemat(
            b, {"meas": {**cols, "Battery_Temp_degC": 0 * t + 25, "TimeStamp": np.array([start] * 2, dtype=object)}}
        )
        return b.getvalue()

    t = np.concatenate([np.arange(0, 101.0), np.arange(1000.0, 1100.0)])
    i = np.where((t > 9.5) & (t < 20.5), -5.0, 0.0)
    q0 = np.cumsum(i) / 3600
    step_t = [160.0, *range(161, 701), 1000.0 - 1]  # logged after the first minute, hole of 5 minutes at the end
    step_i = [-1.0] * 541 + [0.0]
    step_q = [q0[100] - (x - 100) / 3600 for x in step_t[:-1]] + [q0[100] - 600 / 3600 - leak]
    q = np.where(t < 500, q0, q0 + step_q[-1] - q0[100])
    folder = "Panasonic 18650PF Data/25degC/5 pulse disch/"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(folder + "03-11-17_08.00 25degC_5Pulse_HPPC_Pan18650PF.mat", mat(stamp, t, i, q))
        z.writestr(
            folder + "03-11-17_08.02 3390_dis5_10p.mat",
            mat("3/11/2017 8:02:00 AM", np.array(step_t) - 120, step_i, step_q),
        )
        z.writestr(
            "Panasonic 18650PF Data/-10degC/Drive Cycles/06-07-17_08.39 n10degC_US06_Pan18650PF.mat",
            mat(stamp, t[:90], i[:90], q[:90]),
        )
        z.writestr(
            "Panasonic 18650PF Data/25degC/C20/05-08-17_13.26 C20 OCV Test_C20_25dC.mat",
            mat(stamp, np.append(t[:90], 9000.0), np.append(i[:90], 0.0), np.append(q[:90], q[89])),
        )
    return path


def test_panasonic_reader_joins_the_pulse_test(tmp_path):
    a = PanasonicArchive(panasonic_zip(tmp_path / "p.zip"))
    assert "HPPC" in a.tests(25) and a.tests(-10) == ["US06"]
    r = a.load(25, "HPPC", 1.0)
    assert np.sum(r.current) / 3600 == pytest.approx(r.discharged_ah[-1], abs=0.003)
    hole = (r.t > 105) & (r.t < 155)
    assert np.isnan(r.voltage[hole]).all() and np.allclose(r.current[hole], 1.0, atol=0.02)
    assert np.allclose(r.current[(r.t > 710) & (r.t < 990)], 0.0, atol=0.02)
    assert a.load(-10, "US06").current.max() == pytest.approx(5.0)
    assert a.load(25, "C20DisCh").t[-1] < 100  # the pause after the charge is cut off
    with pytest.raises(KeyError, match="available"):
        a.load(0, "US06")
    with pytest.raises(ValueError, match="does not explain"):
        PanasonicArchive(panasonic_zip(tmp_path / "q.zip", leak=0.05)).load(25, "HPPC")
    with pytest.raises(FileNotFoundError, match="download"):
        PanasonicArchive(tmp_path / "missing.zip")
