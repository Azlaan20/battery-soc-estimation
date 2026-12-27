# Li-ion State-of-Charge Estimation: from HPPC test to adaptive Kalman filter

[![CI](https://github.com/Azlaan20/battery-soc-estimation/actions/workflows/ci.yml/badge.svg)](https://github.com/Azlaan20/battery-soc-estimation/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)

The full workflow a battery-management-system engineer follows, end to end:

1. **Characterise** a cell with a simulated **HPPC test** and identify a **second-order (2RC) equivalent-circuit model**:
   the OCV curve, plus R0, R1, τ1, R2 and τ2 as functions of SOC.
2. **Estimate SOC** on a 5-hour **EV drive cycle** with coulomb counting, an **EKF**, a **UKF** and an **adaptive EKF**
   that also tracks resistance growth.
3. **Stress-test** the estimators: wrong initial SOC, current-sensor offset and gain error, voltage quantisation, and an
   **aged cell** (−10 % capacity, +50 % resistance) while the filters still use the fresh-cell model.

**New in 0.2:** the same filters run on recorded laboratory data of real cells: drive cycles from -20 to 40 °C and eight cells over their whole life. The simulation had looked much better than that.

**New in 0.3:** a better model, scored on a second cell it had never seen.

**New in 0.4:** the filter estimates the offset of the current sensor, scored on a third cell.

**New in 0.5:** a filter for model errors that last, scored on a fourth cell. It is no improvement, so the filter of 0.4 stays the recommended one.

## At a glance

| | |
|---|---|
| **Goal** | Estimate how full a lithium-ion battery is, which cannot be measured directly |
| **My role** | Solo project, developed with AI-assisted programming tools |
| **Result** | Average error 1.09 percentage points on a Turnigy cell (all 9 limits met) and 1.24 on a harder Samsung cell (7 of 9 met), both unseen, between -10 and 25 °C. The weak point is the cold |
| **What I learned** | Kalman filters on a battery model, and automatic tests with GitHub Actions |
| **Technology stack** | Python, NumPy, SciPy, GitHub Actions |

## Results on measured cells

**Fourth test (Turnigy Graphene, 47 held-out drive cycles, scored once):**

| Mean of 37 cycles, -10 to 25 °C | Plain EKF | With offset state | New: fading model errors | Limit |
|---|---|---|---|---|
| SOC RMSE | 0.94 pp | 1.09 pp | 1.11 pp | 1.5 pp |
| the same with sensor errors and wrong start | 1.00 pp, worst 1.8 | 0.87 pp, worst 2.2 | 0.87 pp, worst 2.5 | 2.0 pp, 4.0 |
| better than coulomb counting at each temperature | yes | yes | yes | yes |
| cycles that leave the 5 pp band again | 0 | 0 | **2, missed** | 0 |
| criteria met | 9 of 9 | 9 of 9 | **8 of 9** | 9 |

The new filter was built because of the two misses on the Samsung cell. On this cell it is not better than the old one, and its band is 24 % wider. On the Samsung cycles, which were known already, it is **worse** (2.41 instead of 2.08 pp). **So those two misses stay.** The Turnigy cell is easier: its model is off by 18 mV, the Samsung model by 33 mV ([protocol](docs/PROTOCOL_V4.md), [evaluation](docs/EVALUATION.md#10-fourth-protocol-turnigy-graphene-47-held-out-cycles)).

<p align="center"><img src="docs/figures/measured/turnigy.png" width="820"></p>

*Each point is one held-out drive cycle, bars are means. Data: Turnigy Graphene 5000mAh 65C Li-ion Battery Data, P. Kollmeyer and M. Skells, [doi:10.17632/4fx8cjprxm.1](https://doi.org/10.17632/4fx8cjprxm.1), CC BY 4.0.*

**Third test (Samsung 30T, 53 held-out drive cycles, scored once):**

| Mean of 36 cycles, -10 to 25 °C | Plain EKF | With offset state | Limit | |
|---|---|---|---|---|
| SOC RMSE | 1.20 pp | **1.24 pp** | 1.5 pp | met |
| 95 % band holds, sensor errors and wrong start | 86 % | **91 %** | 90 % | **met**, the point missed before |
| SOC RMSE in the same case | 2.23 pp | **2.08 pp**, worst cycle 5.7 | 2.0 pp, 4.0 | **missed** |
| better than coulomb counting at each temperature | not at -10 °C | not at -10 °C | yes | **missed** |

7 of 9 criteria are met. The new state does what it was made for: with sensor errors it has a lower error than the plain EKF in **all 36 cycles**. What remains is the cold: at -10 °C the estimate is up to 5 pp too low ([protocol](docs/PROTOCOL_V3.md), [evaluation](docs/EVALUATION.md#9-third-protocol-samsung-30t-53-held-out-cycles)).

<p align="center"><img src="docs/figures/measured/samsung.png" width="820"></p>

*Each point is one held-out drive cycle, bars are means. Data: Samsung INR21700 30T 3Ah Li-ion Battery Data, P. Kollmeyer, [doi:10.17632/9xyvy2njj3.2](https://doi.org/10.17632/9xyvy2njj3.2), CC BY 4.0.*

**Second test (Panasonic 18650PF, 35 held-out drive cycles, scored once):**

| Plain EKF | Result | Limit | |
|---|---|---|---|
| mean SOC RMSE, -10 to 25 °C | **0.96 pp** | 1.5 pp | met |
| with sensor errors and a wrong start | **1.55 pp**, worst cycle 3.6 | 2.0 pp, 4.0 | met |
| at -20 °C | **1.8 pp** | 2.5 pp | met |
| 95 % band with sensor errors holds | **86 %** | 90 % | **missed** |

8 of 9 criteria are met. The model now has a resistance that falls with current and is fitted to two driving profiles per temperature. On the same cycles the old model gives 1.60 pp, so the change is worth 0.64 pp (95 % interval 0.34 to 0.93). It is one cell, and its reference can be off by up to 3 pp at the end of a cycle ([protocol](docs/PROTOCOL_V2.md), [evaluation](docs/EVALUATION.md#8-second-protocol-panasonic-18650pf-35-held-out-cycles)).

<p align="center"><img src="docs/figures/measured/panasonic.png" width="820"></p>

*Each point is one held-out drive cycle, bars are means. Data: Panasonic 18650PF Li-ion Battery Data, P. Kollmeyer, [doi:10.17632/wykht8y7tg.1](https://doi.org/10.17632/wykht8y7tg.1), CC BY 4.0.*

**First test (LG and Oxford cells, old model):**

Splits and limits were committed before scoring ([protocol](docs/PROTOCOL.md)). Each held-out set was scored once. SOC itself is never measured, the reference is counted charge (uncertainty about 1 percentage point). Details: [evaluation](docs/EVALUATION.md).

| Held-out test | EKF | Adaptive EKF | Limit for the EKF |
|---|---|---|---|
| LG 18650HG2, 32 drive cycles, -10 to 25 °C: mean SOC RMSE | **2.3 pp, missed** | **1.2 pp** | 1.5 pp |
| the same with added sensor errors and a wrong start value | **2.3 pp, missed** | 1.5 pp | 2.0 pp |
| worst of these cycles | 10.1 pp, missed | 5.0 pp | 4.0 pp |
| EKF with parameters of 25 °C only | 5.8 pp | - | - |
| Coulomb counting with the added sensor errors, right start | 4.6 pp | - | - |

| Oxford, 6 aged cells, 367 check-ups at constant current | SOC RMSE |
|---|---|
| model of a fresh cell, unchanged | 4.2 pp |
| **capacity updated from part of a slow discharge** | **0.6 pp** (limit 1.5) |
| resistance estimated online | 5.2 pp, worse than doing nothing |

- **All eight limits for the plain EKF on the LG cell were missed.** Cold and high load were the problem: the old model overestimates the voltage drop. This result stays, the new model does not replace it.
- **With the old model the adaptive EKF is recommended for changing load,** by a rule that was fixed before the test. At constant current it fails, because resistance and SOC look the same.
- **Temperature must be in the model.** Without it, the error at -10 °C is 13 pp.

<p align="center"><img src="docs/figures/measured/temperature.png" width="820"></p>

*Held-out drive cycles. Data: LG 18650HG2 Li-ion Battery Data, [doi:10.17632/b5mj79w5w9.2](https://doi.org/10.17632/b5mj79w5w9.2), CC BY 4.0. Ageing data: Oxford Battery Degradation Dataset 1, ODbL 1.0 ([DATASET.md](docs/DATASET.md)).*

## The original simulation

The estimators only ever see the *identified* model and *measured* signals, never the true cell parameters.

<p align="center"><img src="docs/figures/soc_fresh_cell.png" width="720"></p>

### Results in simulation

Cell and filter share the same model structure here. This checks the code, not the accuracy on a real cell.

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
pytest -q                                   # ~2 min, with an extract of the measured data
python scripts/run_experiments.py           # simulation: all figures + results.json (~30 s)

python scripts/download_data.py             # 770 MB, four public datasets, checked with SHA-256
python scripts/run_lg_benchmark.py --split heldout --out out/lg.json
python scripts/run_oxford_benchmark.py --split heldout --out out/oxford.json
```

More: [architecture](docs/ARCHITECTURE.md), [datasets](docs/DATASET.md), [method](docs/METHODOLOGY.md), [reproduction](docs/REPRODUCIBILITY.md), [security](SECURITY.md), [changes](CHANGELOG.md).

```python
from socest import CellParams, EKF, run, simulate, drive_cycle_current, measure

cell = CellParams()
t, speed, i = drive_cycle_current(cell.capacity_ah)
soc_true, _, _, v = simulate(cell, i, dt=1.0, z0=0.9)
i_meas, v_meas = measure(i, v)
est = run(EKF(cell, z0=0.5, dt=1.0, adaptive=True), i_meas, v_meas)
print(est.x[-1])  # [SOC, v1, v2, resistance factor]
```

## Limitations and next steps

- One LG, one Panasonic, one Samsung and one Turnigy cell, and one Oxford cell type. No LFP, no packs.
- No hysteresis. The offset state is off by default (`offset=True` turns it on). An offset of the voltage or temperature sensor is still unknown to the filter.
- Cold cells under high load: the weakest point on all four cells.
- The sensor errors in the measured-data tests were added by calculation.
- Offline research code, not for use in a battery management system.
- No independent person has reviewed the protocol or the interpretation yet.

## References

- G. L. Plett, *Battery Management Systems, Vol. I & II*, Artech House, 2015.
- G. L. Plett, "Extended Kalman filtering for battery management systems of LiPB-based HEV battery packs, Parts 1–3",
  *J. Power Sources* 134, 2004.
- Idaho National Laboratory, *Battery Test Manual for Electric Vehicles* (HPPC procedure), INL/EXT-15-34184.
- E. A. Wan, R. van der Merwe, "The unscented Kalman filter for nonlinear estimation", IEEE AS-SPCC, 2000.

## License

MIT © Azlaan Ranjha
