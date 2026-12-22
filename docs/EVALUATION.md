# Evaluation

| Evidence | What it can show | Section |
|---|---|---|
| Original simulation, same model in cell and filter | the code does what the theory says | 1 |
| Recorded drive cycles of one real cell, -20 to 40 °C | SOC error with a model from separate tests | 2 |
| Recorded check-ups of six other cells over their life | transfer to other cells and ageing, constant current only | 3 |

Splits, hypotheses and thresholds were committed first ([protocol](PROTOCOL.md)). Each held-out set was scored once, and nothing was changed afterwards.

**Short version: the plain EKF missed most of its limits on the LG cell.** The adaptive EKF did clearly better than expected and is the recommended one, by the rule that was fixed before.

SOC is never measured. The reference is counted charge with an uncertainty of about 1 percentage point (pp), see [DATASET.md](DATASET.md).

## 1. Original simulation

Unchanged and reproduced exactly: [`results.json`](figures/results.json). The errors of 0.10 to 0.25 pp come from a filter that knows the structure of the cell. **They are not a forecast for a real cell.**

## 2. LG 18650HG2: 32 held-out cycles at -10 to 25 °C

[`lg_heldout.json`](../results/lg_heldout.json), 1 s steps, mean over cycles. "Sensor errors": 100 mA current offset, 1 % gain error, noise and coarse voltage steps, all **added** to the recorded signals.

| SOC RMSE [pp] | Measured signals, right start | Sensor errors, right start | Sensor errors, start 70 % instead of 100 % | Development, first column |
|---|---|---|---|---|
| EKF | 2.33 | 2.15 | 2.27 | 1.13 |
| **Adaptive EKF (resistance factor)** | **1.24** | **1.41** | **1.54** | 0.73 |
| UKF | 3.06 | 3.70 | 1.71 | 1.83 |
| EKF with the 25 °C model | 5.79 | 6.20 | 6.42 | 5.36 |
| Coulomb counting | (is the reference) | 4.55 | 34.2 | - |

95 % bootstrap interval over the cycles, measured signals: EKF 1.7 to 3.0 pp, adaptive EKF 0.9 to 1.7 pp. All cycles come from **one cell**, so the interval says nothing about other cells.

| RMSE [pp], measured signals | -20 °C | -10 °C | 0 °C | 10 °C | 25 °C | 40 °C |
|---|---|---|---|---|---|---|
| EKF | 5.4 | 4.3 | 2.6 | 1.6 | 0.9 | 0.7 |
| Adaptive EKF | 3.0 | 2.1 | 1.5 | 0.7 | 0.6 | 0.5 |
| EKF with the 25 °C model | 26.8 | 13.2 | 6.5 | 2.6 | 0.9 | 2.2 |
| Voltage of the model alone [mV] | 126 | 72 | 53 | 34 | 18 | 18 |

<p align="center"><img src="figures/measured/temperature.png" width="820"></p>

*Each point is one held-out cycle.*

<p align="center"><img src="figures/measured/heldout_cycle.png" width="760"></p>

*A held-out cycle on which the plain EKF does badly. Its interval does not contain the reference for most of the time.*

### More cases, mean RMSE [pp]

| Change to the measured input | EKF | Adaptive EKF |
|---|---|---|
| start value 30 % instead of 100 % | 1.81 | 1.15 |
| current offset -100 mA | 2.49 | 1.73 |
| voltage offset +10 mV | 3.24 | 1.81 |
| temperature reading 5 K too high | 1.04 | 0.92 |
| assumed capacity 10 % too high | 4.24 | 3.09 |

A temperature reading that is 5 K too **high** *improves* the result. It lowers the assumed resistance, which was too large (next section). This is two errors that cancel, not a feature.

### Where it fails, and a likely reason

- **Cold and high load.** The worst cycle is Mixed7 at -10 °C: 9.1 pp with the EKF, 1.9 pp with the adaptive one. US06, the profile with the highest load, is the worst at 0, 10 and 25 °C and the second worst at -10 °C.
- **The model overestimates the voltage drop.** The measured voltage was above the model on average in all 32 cycles (by 105 mV for US06 at -10 °C), and the EKF therefore reads the SOC too high. The adaptive filter compensates by lowering its resistance factor to 0.84 to 0.95 in 28 of the 32 cycles.
- **Likely reason, not tested:** the resistance of a cell falls at high current, most of all in the cold. The model has no such dependence. It uses one resistance for small and large pulses alike.
- **Even the adaptive EKF** reached 5.6 pp in Mixed8 at -10 °C. A few of its cycles never stay within 3 pp.
- **UKF.** It is worse than the EKF with the right start value, and better with a wrong one. Close to 100 % its sigma points reach beyond the end of the OCV curve. This was already visible on the development data.
- **-20 °C** is outside the useful range of this model: 126 mV voltage error, 5.4 pp SOC error.

## 3. Oxford cells: 6 held-out cells, 367 check-ups, 100 to 78 % capacity

[`oxford_heldout.json`](../results/oxford_heldout.json). Model from cell 1 when new, 1C discharge, start value 80 % instead of 100 %. One check-up was excluded, because its slow discharge does not cover the voltage window (cell 5, cycle 5000).

| | SOC RMSE | below 85 % capacity | worst check-up | Mean capacity error |
|---|---|---|---|---|
| Model of the fresh cell, unchanged | 4.17 pp | 6.37 pp | 7.7 pp | 14.7 % |
| **Capacity updated** from part of a slow discharge | **0.63 pp** | 0.96 pp | 1.5 pp | 0.9 % |
| Resistance online | 5.20 pp | 8.03 pp | 9.7 pp | 14.7 % |
| Resistance and capacity online | 2.15 pp | 3.29 pp | 5.1 pp | 0.3 % at the end of the test |

<p align="center"><img src="figures/measured/ageing.png" width="820"></p>

- **Transfer between new cells works:** 0.1 to 0.5 pp in the first check-up of cells 3 to 8.
- **The result of the capacity update is favourable by design.** It uses the slow discharge of the same check-up whose full charge defines the reference. The window from 4.1 to 3.4 V covers most of the charge. In a vehicle nobody discharges that slowly.
- **"0.3 % at the end"** comes after a complete discharge. Until then the capacity estimate is worse, which is why the SOC error is larger.
- **Constant current is the hardest case for online resistance.** It cannot be separated from SOC. On the LG drive cycles, where the current changes all the time, the same adaptive filter was the best.

## 4. Hypotheses

| | Result |
|---|---|
| H1 at 0 °C and below, temperature-dependent parameters halve the error | supported: 2.6 against 6.5 pp at 0 °C, 4.3 against 13.2 pp at -10 °C |
| H2 the UKF is not better by more than 0.2 pp | **not supported.** Worse with the right start (3.06 against 2.33), but better by 0.56 pp with sensor errors and a wrong start |
| H3 the resistance factor helps with clean signals but not with a current offset | **half wrong.** It helps in both: 1.41 against 2.15 pp with the offset |
| H4 at constant current, online resistance is worse than doing nothing | supported: 5.20 against 4.17 pp |
| H5 a capacity update beats online resistance and capacity | supported: 0.63 against 2.15 pp |

## 5. Acceptance criteria

The criteria L1 to L8 were written for the plain EKF, the estimator recommended before the test. The last column shows the adaptive EKF **for information only**.

| | Criterion | EKF | Met | Adaptive EKF |
|---|---|---|---|---|
| **L1** | measured signals: mean ≤ 1.5 pp, each temperature ≤ 2.5 pp | 2.33; up to 4.32 | **no** | 1.24; up to 2.14 |
| **L2** | sensor errors, wrong start: mean ≤ 2.0 pp, worst cycle ≤ 4.0 pp | 2.27; 10.1 | **no** | 1.54; **5.0** |
| **L3** | within 5 pp after ≤ 600 s (median), 0 cycles never | 29 s; 3 never | **no** | 27 s; 0 never |
| **L4** | coverage ≥ 0.90 in L1 and L2 | 0.81; 0.86 | **no** | 0.97; 0.97 |
| **L5** | voltage of the model alone ≤ 40 mV | 44 mV | **no** | same model |
| **L6** | sensor errors, right start: better than Coulomb counting at each temperature | not at -10 °C (4.39 against 3.93) | **no** | yes |
| **L7** | mean at -20 and 40 °C ≤ 2.5 pp | 3.90 | **no** | 2.21 |
| **L8** | capacity 10 % too high: ≤ 3.5 pp | 4.24 | **no** | 3.09 |
| O1 | capacity update: mean RMSE ≤ 1.5 pp | 0.63 | yes | - |
| O2 | capacity update: mean error ≤ 2.5 % | 0.9 % | yes | - |
| O3 | better than the fresh model in each cell | yes | yes | - |
| X1 | invalid steps | 0 | yes | 0 |

**All eight LG criteria were missed by the plain EKF.** They had been set from three development profiles, which were gentler than the held-out ones. Three profiles were too few to set limits.

**Recommended estimator.** The rule from the protocol: the EKF, unless another is better by at least 0.3 pp in both L1 and L2. The adaptive EKF is better by 1.09 and 0.73 pp, so it is recommended **for drive cycles**. It was better in 30 of 32 cycles
with measured signals, but only in 18 of 32 with sensor errors and a wrong start. Its advantage there comes from avoiding large errors. It still misses the worst-case limit of L2. For constant current it must not be used without a capacity update.

## 6. Run time

Median per step in Python on a laptop while eleven processes ran: EKF 0.25 ms, adaptive EKF 0.27 ms, UKF 0.84 ms. A step covers 1 s of data. The highest 95th percentile of a cycle was 2.3 ms for the EKF under this load. No embedded target was tested.

## 7. Not shown by these data

- Aged cells under changing load, other cells of the LG type, other chemistries (above all LFP, with its flat OCV curve)
- Hysteresis, self-discharge, packs, cell balancing, fast charging
- Real sensor errors: all of them were added by calculation
- Accuracy better than about 1 pp, because of the reference

The held-out data have been seen now. A model with load-dependent resistance would be the obvious next step, and it needs new data for an unbiased score.
No independent person has reviewed the protocol, the code or the interpretation yet.
