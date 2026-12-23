# Third protocol: a third cell

Written and committed before any measurement of the Samsung cell was opened. Only names and sizes of its files had been seen. The [first](PROTOCOL.md) and [second protocol](PROTOCOL_V2.md) and their results stay as they are. **On the Panasonic cell L4 was missed:** with a wrong start and sensor errors, 86 % instead of 90 % of the true values were inside the stated 95 % band.

## Reason and change

The filter knew nothing about an offset of the current sensor. It counts that offset as charge, so the estimate drifts away while the band stays narrow.

The new estimator **`ekf_offset`** has two changes:

1. The offset of the current sensor is a fourth state, starting at 0 with a standard deviation of 0.1 A.
2. An unknown error of current gain and capacity (2 %) is carried in the covariance but not estimated (Schmidt-Kalman filter).

All other settings are those of the plain EKF. They were tried on cycles that had been scored before:

| Seen cycles, mean | | Error, pp | Inside the 95 % band | Half width of the band, pp |
|---|---|---|---|---|
| Panasonic, sensor errors | plain EKF | 1.49 | 0.890 | |
| | with offset | **1.03** | **0.931** | |
| LG, sensor errors | plain EKF | 0.89 | 1.000 | 2.66 |
| | with offset | **0.68** | 0.996 | 2.89 |
| LG, clean | plain EKF | **0.71** | 0.996 | 2.70 |
| | with offset | 0.76 | 0.996 | 2.92 |

A quarter of the Panasonic and a seventh of the LG cycles were used, 10 °C to -20 °C and 40 °C mixed. The better coverage does not come from a wider band alone, because the error falls too. Without sensor errors the fourth state costs a little accuracy. A larger start value of 0.2 A was tried and dropped: it is worse at -20 °C after a wrong start.

## Data

[Samsung INR21700 30T](https://doi.org/10.17632/9xyvy2njj3.2), 3 Ah, CC BY 4.0, measured by P. Kollmeyer at McMaster University on the same kind of tester and with the same tests as the LG cell. Another manufacturer, another size and a cell made for high power. **One cell, new, one laboratory.**

| | Cycles, at each of 40, 25, 10, 0, -10 and -20 °C |
|---|---|
| Identification | slow cycle at 25 °C, pulse tests, UDDS, Mixed1 and Mixed2 |
| **Held out** | **HWFET, LA92, US06, Mixed3 to Mixed8**, 53 cycles (without Mixed5 at 40 °C, see below) |

The test "PausCycl" is not used, as for the LG cell. The parameters come from the identification tests alone, with the procedure of the second protocol.

## Acceptance criteria

L1 to L8 and X1 of the [second protocol](PROTOCOL_V2.md#acceptance-criteria) with unchanged limits, now for `ekf_offset`. L7 covers -20 °C and 40 °C, as in the first protocol.

Reported in addition, without a limit: the width of the band, the plain EKF, UKF and adaptive EKF on the same cycles, a negative offset, and errors of voltage and temperature sensors.

**H7.** With sensor errors, `ekf_offset` has a lower mean error than the plain EKF, and its coverage is closer to 95 %.

**Expected weakness.** At -20 °C with a negative offset both filters were outside their band on the LG cell too often (0.80 with offset, 0.57 without).

The held-out set is scored **once**.

**Changed after the first freeze, before any score:** the first start of the run stopped in the pulse test, because the log has holes of up to 135 s. They lie at the start of a discharge, and the charge counter shows that the full current of 0.9 A flowed in them. The reader now fills the current from the counter and marks the voltage as unknown, as it already did for the Panasonic cell. Only identification files were opened for this.

**Changed a second time, again before any score:** the next start stopped at Mixed3 at 40 °C. Three held-out logs at 40 °C are damaged: the clock jumps back or minutes are missing while a current of unknown course flowed. Only time, current and charge around the holes were looked at. The rule for every drive cycle is now: **a log counts up to its first defect** (hole above 90 s, clock running backwards), **and a cycle of which less than half is left is taken out.**

| At 40 °C | Used |
|---|---|
| Mixed3 | 2.78 of 2.87 Ah |
| Mixed4 | 2.87 of 2.87 Ah |
| Mixed5 | nothing: the hole begins within the first minute |

This touches only L7, the edge temperatures. The main temperatures are complete.

```bash
python scripts/download_data.py --only samsung
python scripts/run_samsung_benchmark.py --split heldout --out results/samsung_heldout.json
python scripts/evaluate_v2.py results/samsung_heldout.json --estimator ekf_offset --out results/samsung_criteria.json
```
