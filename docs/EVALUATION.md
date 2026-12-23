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

The LG and Oxford data have been seen now. The next section scores an improved model on data of another cell.

## 8. Second protocol: Panasonic 18650PF, 35 held-out cycles

The first test failed at cold and high load. The model now has a resistance that falls with current, and one joint fit to a few driving profiles ([PROTOCOL_V2.md](PROTOCOL_V2.md), with the settings and code frozen in `configs/freeze_v2.json` before scoring). LG data could not give an unbiased score any more, so a cell of another manufacturer was used. Filter settings and limits are the old ones. Scored once.

| | Criterion | Plain EKF | Met | Adaptive EKF |
|---|---|---|---|---|
| L1 | measured signals: mean ≤ 1.5 pp, each temperature ≤ 2.5 pp | **0.96** (95 % interval 0.78 to 1.15); up to 1.22 | yes | 1.04; up to 1.41 |
| L2 | sensor errors, wrong start: mean ≤ 2.0 pp, worst cycle ≤ 4.0 pp | **1.55** (1.28 to 1.85); 3.62 | yes | 1.97; 3.96 |
| L3 | within 5 pp after ≤ 600 s (median), 0 cycles never | 6 s; 0 | yes | 6 s; 0 |
| **L4** | coverage ≥ 0.90 in L1 and L2 | 0.95; **0.86** | **no** | 0.95; 0.82 |
| L5 | voltage of the model alone ≤ 40 mV | 25 mV | yes | same model |
| L6 | sensor errors, right start: better than Coulomb counting at each temperature | yes, 2.6 against 6.6 pp at -10 °C | yes | yes |
| L7 | mean at -20 °C ≤ 2.5 pp | 1.80 (0.93 to 2.67) | yes | 1.85 |
| L8 | capacity 10 % too high: ≤ 3.5 pp | 1.69 | yes | 2.03 |
| X1 | invalid steps | 0 | yes | 0 |

28 cycles from -10 to 25 °C, 7 at -20 °C for L7. The intervals draw whole cycles again. They describe this one cell, not others. Numbers: `results/panasonic_criteria.json`.

**Eight of nine criteria are met. L4 is missed:** with sensor errors, the 95 % band of the filter holds only 86 % of the samples. The filter does not know about offset errors of the sensors, so it is too sure of itself. A state for the current offset came next, see section 9.

**H6 is supported.** On the same cycles the new model lowers the mean RMSE from 1.60 to 0.96 pp. The change is -0.64 pp (95 % interval -0.93 to -0.34), better in 23 of 28 cycles. At -20 °C it falls from 4.17 to 1.80 pp. The old model would have missed L1, L2, L4 and L7 here. It is better in one case: with a capacity that is 10 % too high (1.27 against 1.69 pp).

![SOC error of old and new model](figures/measured/panasonic.png)

**Recommended estimator.** By the rule of the protocol it is the plain EKF here, because no other one is better by 0.3 pp in both L1 and L2. The adaptive EKF helped the old model on the LG cell, where it made up for the wrong resistance. With a better model it brings nothing.

### Weak points

- **-20 °C with sensor errors and a wrong start:** 3.5 pp on average, 6.4 pp in the worst cycle, coverage 0.54. There was no limit for this case.
- **A temperature reading 5 K too high:** 2.3 pp on average, 4.1 pp at -10 °C, 7.0 pp in the worst cycle. Here the adaptive EKF is better (1.4 pp).
- **The reference** can be wrong by up to 3 pp at the end of a cycle, because the capacity of this ageing cell had to be derived from its charges. The errors above are partly errors of the reference.
- **Expectation that was wrong:** L7 was expected to fail. The two cycles used for the fit at -20 °C are harder (3.3 pp) than the seven held-out ones.
- **Limited independence:** same laboratory group, same tester format, one cell. Two driving profiles of the cell itself are needed for the identification.

These cycles have been seen now as well.

## 9. Third protocol: Samsung 30T, 53 held-out cycles

L4 was missed on the Panasonic cell, because the filter knew nothing about an offset of the current sensor. `ekf_offset` estimates that offset and carries an unknown gain error in its covariance ([PROTOCOL_V3.md](PROTOCOL_V3.md), frozen in `configs/freeze_v3.json`). Scored once, on a cell of a third manufacturer.

| | Criterion | With offset | Met | Plain EKF |
|---|---|---|---|---|
| L1 | measured signals: mean ≤ 1.5 pp, each temperature ≤ 2.5 pp | **1.24** (95 % interval 0.93 to 1.61); up to 2.17 | yes | 1.20; up to 2.16 |
| **L2** | sensor errors, wrong start: mean ≤ 2.0 pp, worst cycle ≤ 4.0 pp | **2.08** (1.67 to 2.55); **5.7** | **no** | 2.23; 5.9 |
| L3 | within 5 pp after ≤ 600 s (median), 0 cycles never | 46 s; 0 | yes | 46 s; 0 |
| **L4** | coverage ≥ 0.90 in L1 and L2 | 0.957; **0.910** | **yes** | 0.948; **0.860** |
| L5 | voltage of the model alone ≤ 40 mV | 33 mV | yes | same model |
| **L6** | sensor errors, right start: better than Coulomb counting at each temperature | not at -10 °C (2.48 against 2.04) | **no** | not at -10 °C |
| L7 | mean at -20 and 40 °C ≤ 2.5 pp | 1.05 | yes | 1.04 |
| L8 | capacity 10 % too high: ≤ 3.5 pp | 2.28 | yes | 2.77 |
| X1 | invalid steps | 0 | yes | 0 |

36 cycles from -10 to 25 °C, 17 at -20 and 40 °C for L7. Numbers: `results/samsung_criteria.json`.

![Error and coverage with and without the offset state](figures/measured/samsung.png)

**H7 is supported.** With sensor errors the offset state lowers the error by 0.18 pp (interval 0.14 to 0.23) and is better in all 36 cycles. The coverage rises by 5 points (2 to 10). The band becomes about 10 % wider. With clean signals it costs 0.05 pp.

**Why L2 and L6 are missed: the cold, not the sensors.** The three cycles above 4 pp are all at -10 °C, and the estimate is too low there. In the two worst ones it is already 4 pp too low with clean signals, so it is an error of the cell model. Two identification profiles per temperature are not enough for this load. Coulomb counting looks good in L6, because it starts at the right value and a cold cycle lasts only 40 minutes: an offset has little time to add up.

**L4 is met on average only.** In 2 cycles at -10 °C and 2 at 0 °C less than 40 % of the values are inside the band.

**Also seen:**

- **-20 °C with sensor errors and a wrong start:** 2.3 pp on average, 5.9 pp in the worst cycle, coverage 0.81.
- **A temperature reading 5 K too high:** 2.4 pp, coverage 0.81. The filter does not know this error either. The adaptive EKF does better here (1.9 pp).
- **The adaptive EKF is worse** than the plain one in all other cases, as on the Panasonic cell.

**Recommended estimator:** the EKF with offset state, for cells with a model identified at the temperature of use. Below 0 °C its band must not be trusted.

## 10. Fourth protocol: Turnigy Graphene, 47 held-out cycles

L2 and L6 were missed on the Samsung cell. `ekf_fading` was made for this: it carries model errors that last for minutes ([PROTOCOL_V4.md](PROTOCOL_V4.md), frozen in `configs/freeze_v4.json`). Scored once, on a cell of a fourth manufacturer.

| | Criterion | New filter | Met | With offset (0.4) | Plain EKF |
|---|---|---|---|---|---|
| L1 | measured signals: mean ≤ 1.5 pp, each temperature ≤ 2.5 pp | 1.11 (95 % interval 0.99 to 1.25); up to 1.49 | yes | 1.09; up to 1.41 | 0.94; up to 1.14 |
| L2 | sensor errors, wrong start: mean ≤ 2.0 pp, worst cycle ≤ 4.0 pp | 0.87 (0.73 to 1.02); 2.5 | yes | 0.87; 2.2 | 1.00; 1.8 |
| **L3** | within 5 pp after ≤ 600 s (median), 0 cycles never | 5 s; **2** | **no** | 9 s; 0 | 9 s; 0 |
| L4 | coverage ≥ 0.90 in L1 and L2 | 0.996; 0.997 | yes | 0.994; 0.998 | 0.999; 0.999 |
| L5 | voltage of the model alone ≤ 40 mV | 18 mV | yes | same model | same model |
| L6 | sensor errors, right start: better than Coulomb counting at each temperature | yes, 1.6 against 4.2 at -10 °C | yes | yes, 1.3 | yes, 1.3 |
| L7 | mean at 40 °C ≤ 2.5 pp | 0.76 | yes | 0.73 | 0.52 |
| L8 | capacity 10 % too high: ≤ 3.5 pp | 2.18 | yes | 2.08 | 2.62 |
| X1 | invalid steps | 0 | yes | 0 | 0 |
| **H8** | against `ekf_offset` after a wrong start: lower mean error, band not wider | 0.871 against 0.869 pp; band ±3.90 against ±3.13 pp | **no** | | |

37 cycles from -10 to 25 °C, 10 at 40 °C for L7. Numbers: `results/turnigy_criteria.json`. The two older filters were not the subject of the protocol, but ran in the same scored run.

![Error and coverage of three filters](figures/measured/turnigy.png)

**The new filter is no improvement.** Its error is the same as with the offset state (difference 0.00 pp, interval -0.08 to +0.08). It is better at 0 °C and worse at -10 °C.

**Why L3 is missed.** In two short cycles at -10 °C, HWFET and US06, the estimate leaves the 5 pp band again near the end (5.6 and 5.4 pp). The other filters stay at 4.5 pp or below.

**The band is too cautious here.** A 95 % band should hold 95 % of the time, not 99.7 %. The noise was chosen for cells with a worse model. So L4 is met on this cell, but it does not show that the width is right.

**This cell is easier.** The model alone is off by 18 mV, on the Samsung cell by 33 mV. L2 and L6 are met here by all three filters, so the reason is the cell and not the new filter.

### The Samsung cycles again

Known cycles, therefore no fresh test (`results/samsung_heldout_v4.json`).

| Samsung, mean of 36 cycles | With offset (0.4) | New filter |
|---|---|---|
| L1 measured signals | 1.24 pp | **1.57 pp, over the limit** |
| L2 sensor errors, wrong start | 2.08 pp; worst 5.7 | 2.41 pp; worst 5.6 |
| L4 coverage | 0.957; 0.910 | 0.928; **0.849, below the limit** |
| L6 at -10 °C, counting gives 2.04 pp | 2.48 pp | 3.07 pp |

**L2 and L6 stay missed on this cell, and the new filter makes it worse.** It trusts the voltage more. In the cold the voltage model has a lasting error in one direction, so the estimate is pulled further down (at -10 °C on average 2.4 instead of 2.0 pp too low with clean signals). The development cycles showed the opposite (4.2 → 2.3 pp), but there were only 12 of this cell.

**Recommended estimator:** still `ekf_offset`. What would help below 0 °C is a better cell model, not another filter.

No independent person has reviewed the protocol, the code or the interpretation yet.
