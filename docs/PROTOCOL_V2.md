# Second protocol: load-dependent resistance, tested on another cell

Written and committed before any estimator or voltage model was run on the held-out cycles named below. The [first protocol](PROTOCOL.md) and its result stay as they are: **the plain EKF missed all eight limits on the LG cell.** This protocol does not replace that result.

## What changed in the model

1. **Resistance falls with current.** A resistance `R` now drops `R · i0 · asinh(i / i0)` instead of `R · i`. This is the shape of the Butler-Volmer equation with symmetric coefficients. One value `i0` per temperature. `i0 = ∞` gives the old model.
2. **The pulse tests are adjusted to driving profiles, all temperatures in one fit.** R0, R1 and R2 get one factor and one slope over SOC per temperature, `i0` one value per temperature, and all share two time constants. The fit follows the measured cell temperature, because a cold cell warms by up to 15 K while driving. It uses the counted charge as SOC, so it is part of the identification and never sees held-out cycles.
3. **The OCV curve is the C/20 discharge branch**, not the mean of discharge and charge. The slow charge stopped before the cell was full, which bends the mean near 100 %.

Two earlier versions were tried and dropped on development data: a grid search that treated each temperature as constant (-20 °C on the Panasonic identification cycles: 14 pp), and the fit without the slope over SOC.

The filter equations, all filter settings and all simulated sensor errors are the ones of the first protocol.

## Data

| Data | Use |
|---|---|
| LG 18650HG2, all cycles | development. All of them have been seen, also the former held-out set. UDDS, Mixed1 and Mixed2 are used for the fit |
| Panasonic 18650PF, C/20 cycle at 25 °C, pulse tests at -20 to 25 °C, `Cycle_1` and `Cycle_2` at each temperature | identification |
| **Panasonic, 28 cycles at 25, 10, 0 and -10 °C** (Cycle_3, Cycle_4, US06, HWFET, UDDS, LA92, NN) | **held out, main result** |
| **Panasonic, the same 7 cycles at -20 °C** | **held out, edge of the range** |

Settings: `configs/panasonic_benchmark.json`. Another manufacturer, another cell type, another load profile (a scaled pick-up truck), but the same laboratory group and tester format. It is again **one cell**.

*Not used:* the tests with rising temperature, the second HWFET at 25 °C, and long files that repeat the single cycles.

*Already seen of the held-out cycles:* duration, charge, temperature range, current range, first and lowest voltage, and the resting voltage after each cycle, which is the start of the next charge (see below).

## Reference

SOC is counted charge divided by a capacity, from 100 % after a full charge. The cell **aged during the tests**: its 1C capacity fell from about 2.8 to 2.4 Ah between March and July 2017. One capacity for all temperatures would therefore be wrong.

The capacity of each temperature series comes from the full charges between its drives: counted charge divided by the missing SOC, which follows from the resting voltage before the charge on the C/20 discharge curve. The median counts.

| Series | 25 °C | 10 °C | 0 °C | -10 °C | -20 °C |
|---|---|---|---|---|---|
| Capacity [Ah] | 2.830 | 2.753 | 2.735 | 2.718 | 2.721 |
| Range over the charges | 2.77 to 2.85 | 2.71 to 2.79 | 2.72 to 2.79 | 2.70 to 2.73 | 2.72 |

- Another way to read the resting voltage (mean of charge and discharge curve) gives 2 to 6 % less. **The reference can be wrong by up to about 3 percentage points at the end of a cycle**, more than for the LG cell.
- The C/20 discharge itself returned 2.99 Ah in May, which does not fit the charges. A tester offset of about 7 mA over 20 h would explain it. Only its shape is used, not its capacity.
- The estimator gets the same capacity as the reference. A known capacity is therefore assumed. Criterion L8 tests a wrong one.
- The OCV curve is used both for the capacity and in the filter. The two are not fully independent.

## Acceptance criteria

The same criteria and limits as in the first protocol, with the same estimator, the **plain EKF**. Only L7 differs: there is no test at 40 °C, so it covers -20 °C alone, which is harder.

| | Criterion | Threshold |
|---|---|---|
| L1 | EKF, clean, mean RMSE; and at each of the four temperatures | ≤ 1.5 pp; ≤ 2.5 pp |
| L2 | EKF, sensor errors and wrong start (70 % instead of 100 %), mean RMSE; worst cycle | ≤ 2.0 pp; ≤ 4.0 pp |
| L3 | same case: median time to stay within 5 pp; cycles that never do | ≤ 600 s; 0 |
| L4 | coverage in L1 and L2 | ≥ 0.90 each |
| L5 | voltage RMSE of the model alone, mean over cycles | ≤ 40 mV |
| L6 | sensor errors, right start: EKF better than Coulomb counting at each temperature | yes |
| L7 | EKF, clean, mean RMSE at -20 °C | ≤ 2.5 pp |
| L8 | EKF with a capacity 10 % too high, mean RMSE | ≤ 3.5 pp |
| X1 | steps with NaN or a negative variance | 0 |

**Comparison with the old model.** The same held-out cycles are also scored with the identification of the first protocol (`configs/panasonic_benchmark_v1.json`: no load dependence, no fit to driving profiles, mean OCV curve). Expectation **H6**: the new model lowers the mean RMSE of the plain EKF with clean signals.

**Which estimator is recommended:** the EKF, unless another one is better by at least 0.3 pp in both L1 and L2.

The held-out set is scored **once** and the result is kept whatever it is. `configs/freeze_v2.json` holds the SHA-256 of the code, settings, data manifest and locked packages used for it; `python scripts/freeze.py` compares them.

**Expected weakness.** On the two Panasonic identification cycles at -20 °C the error is still about 3.3 pp, although the model was fitted to them. L7 will probably be missed. The limit stays.

## Commands

```bash
python scripts/download_data.py --only panasonic
python scripts/run_panasonic_benchmark.py --split heldout --out results/panasonic_heldout.json
python scripts/run_panasonic_benchmark.py --split heldout --config configs/panasonic_benchmark_v1.json --out results/panasonic_heldout_v1_model.json
```
