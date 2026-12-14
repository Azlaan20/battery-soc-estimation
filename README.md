# Li-ion State-of-Charge Estimation: from HPPC test to adaptive Kalman filter

[![CI](https://github.com/Azlaan20/battery-soc-estimation/actions/workflows/ci.yml/badge.svg)](https://github.com/Azlaan20/battery-soc-estimation/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)

The full workflow a battery-management-system engineer follows, end to end:

1. **Characterise** a cell with a simulated **HPPC test** and identify a **second-order (2RC) equivalent-circuit model**:
   the OCV curve, plus R0, R1, τ1, R2 and τ2 as functions of SOC.
2. **Estimate SOC** on a 5-hour **EV drive cycle** with coulomb counting, an **EKF**, a **UKF** and an **adaptive EKF**
   that also tracks resistance growth.
3. **Stress-test** the estimators: wrong initial SOC, current-sensor offset and gain error, voltage quantisation, and an
   **aged cell** (−10 % capacity, +50 % resistance) while the filters still use the fresh-cell model.

The estimators only ever see the *identified* model and *measured* signals, never the true cell parameters.

<p align="center"><img src="docs/figures/soc_fresh_cell.png" width="720"></p>

## Key results

All numbers come from `python scripts/run_experiments.py` (see [`docs/figures/results.json`](docs/figures/results.json)).
SOC errors are in percentage points, measured after the first 10 minutes.

| Estimator | Fresh cell, RMSE / max | Aged cell, RMSE / max | Notes |
|---|---|---|---|
| Coulomb counting, start 65 % (true 95 %) | 31.9 / 33.6 | 28.5 / 30.0 | never corrects the initial error |
| Coulomb counting, perfect start | 2.1 / 3.6 | 1.7 / 2.9 | drifts from the 20 mA sensor offset and the capacity error |
| EKF | **0.13** / 0.34 | 1.27 / 3.43 | consistent on the fresh cell (100 % inside ±3σ), biased once the cell ages |
| UKF | 0.13 / 0.35 | 1.32 / 3.68 | same as EKF: the 2RC model is only mildly nonlinear |
| **Adaptive EKF** (resistance factor k) | **0.10** / 0.19 | **0.25** / 0.47 | estimates k = 1.52 (true 1.50), 5× lower error than the EKF on the aged cell |

| Model identification from HPPC | Result |
|---|---|
| OCV curve, 10–95 % SOC | max. error 5.6 mV |
| R0 / R2 / τ2 | within 6.6 % / 4.5 % / 2.7 % of the true values |
| R1 / τ1 (fast branch, 10 s pulses at 1 s sampling) | within 12 % / 19 % |
| Relaxation fit residual | 2.0 mV RMS (voltage noise 2 mV + 1 mV ADC step) |

Starting the EKF and UKF from any initial guess between 5 % and 100 %, both are within 0.1 percentage points
of the true SOC after 30 minutes.

<p align="center"><img src="docs/figures/identification.png" width="860"></p>

## Method

**Cell model** (`src/socest/cell.py`):

```
V = OCV(z) − v1 − v2 − R0(z)·i           z' = −i / (3600·Q)
v1[k+1] = e^(−Δt/τ1) v1[k] + R1 (1 − e^(−Δt/τ1)) i[k]       (exact zero-order-hold discretisation)
v2[k+1] = e^(−Δt/τ2) v2[k] + R2 (1 − e^(−Δt/τ2)) i[k]
```

The "true" cell has SOC-dependent resistances and time constants, so the lookup tables identified at 10 % steps
only approximate it, as they would on a real cell.

**Identification** (`src/socest/identify.py`):

- **OCV** comes from the voltage after 1 h of rest at each SOC level, with SOC from coulomb counting of the test current.
- **R0** is the instantaneous voltage step at the start of the 10 s discharge pulse.
- **R1, τ1, R2, τ2** come from a bounded nonlinear least-squares fit (`scipy.optimize.least_squares`) of the relaxation
  after the C/2 discharge. The exponential amplitudes are converted into resistances using the known load history.
- R0 is assigned to the SOC of the pulse and the RC parameters to the SOC of their relaxation, so the two are not
  shifted by one SOC step.

**Estimators** (`src/socest/estimators.py`):

- **EKF** with analytic Jacobians. dOCV/dz comes from the derivative of the PCHIP-interpolated OCV table.
- **UKF** with scaled sigma points (α = 0.5). With α = 1 the sigma points spread past 0 % and 100 % SOC on a 30 %
  initial error, and the UKF needed 190 s instead of 1 s to settle.
- **Adaptive EKF.** The state is augmented with a scale factor k on R0, R1 and R2, modelled as a random walk. Resistance
  growth is the dominant ageing effect, and an unmodelled R maps straight into SOC error through the voltage measurement.
- **Tuning.** The SOC process noise was raised from 10⁻⁵ to 10⁻⁴ per step. With the lower value the filter was
  overconfident: only 1 % of samples fell inside its ±3σ band, because the OCV-table error acts as a bias. With the
  higher value 100 % fall inside, and the RMSE halves.

**Sensors** (`src/socest/sensors.py`): current offset 20 mA, gain error 0.5 %, 10 mA noise; voltage noise 2 mV and 1 mV ADC resolution.

**Drive cycle** (`src/socest/profiles.py`): urban, suburban and motorway phases are converted to battery power with a
road-load model (1.9 t vehicle, regenerative braking, auxiliaries), then scaled to one cell of a 108s48p, ~58 kWh pack.
The peak cell current is ±2.4 C.

<p align="center"><img src="docs/figures/soc_aged_cell.png" width="720"></p>
<p align="center"><img src="docs/figures/drive_cycle.png" width="720"></p>

## Quick start

```bash
git clone https://github.com/Azlaan20/battery-soc-estimation.git
cd battery-soc-estimation
pip install -e ".[dev]"
pytest -q                                   # 7 tests, ~5 s
python scripts/run_experiments.py           # all figures + results.json (~30 s)
```

```python
from socest import CellParams, EKF, run, simulate, drive_cycle_current, measure

cell = CellParams()
t, speed, i = drive_cycle_current(cell.capacity_ah)
soc_true, _, _, v = simulate(cell, i, dt=1.0, z0=0.9)
i_meas, v_meas = measure(i, v)
est = run(EKF(cell, z0=0.5, dt=1.0, adaptive=True), i_meas, v_meas)
print(est.x[-1])    # [SOC, v1, v2, resistance factor]
```

## Limitations and next steps

- No temperature dependence and no OCV hysteresis. Both matter for LFP cells and in winter. A thermal model and a
  one-state hysteresis model (Plett) would be the next additions.
- Capacity fade is not estimated. It is observable only over long windows, for example with a separate slow filter
  between two rested OCV points (dual estimation).
- Validation on measured cell data, such as public drive-cycle datasets, would replace the synthetic drive cycle.

## References

- G. L. Plett, *Battery Management Systems, Vol. I & II*, Artech House, 2015.
- G. L. Plett, "Extended Kalman filtering for battery management systems of LiPB-based HEV battery packs, Parts 1–3",
  *J. Power Sources* 134, 2004.
- Idaho National Laboratory, *Battery Test Manual for Electric Vehicles* (HPPC procedure), INL/EXT-15-34184.
- E. A. Wan, R. van der Merwe, "The unscented Kalman filter for nonlinear estimation", IEEE AS-SPCC, 2000.

## License

MIT © Azlaan Ranjha
