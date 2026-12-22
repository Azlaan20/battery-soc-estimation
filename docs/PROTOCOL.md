# Evaluation protocol (written before the held-out runs)

This file was committed before any held-out result existed. Each held-out set is scored **once**, and the result is kept whatever it is. If a result leads to a change, that set counts as development data from then on.

## Part L: one cell, drive cycles, six temperatures (LG 18650HG2)

| Data | Use |
|---|---|
| C/20 cycle at 25 °C, pulse tests at -20, -10, 0, 10, 25 and 40 °C | identification |
| UDDS, Mixed1, Mixed2 at every temperature | development: filter settings, choice of time constants |
| **32 other cycles at 25, 10, 0 and -10 °C** (US06, LA92, HWFET, Mixed3 to Mixed8) | **held out, main result** |
| **13 other cycles at 40 and -20 °C** | **held out, edge of the temperature range**, reported separately |

Settings: `configs/lg_benchmark.json`.

*Excluded before scoring:* HWFET at 25 °C (the file holds only 10 minutes of rest), Mixed4 to Mixed8 at 40 °C (stopped after 0.19 Ah, chamber at 23 °C), Mixed4 at -10 °C (416 s are missing in the log), Mixed3 at 10 and 0 °C (not in the dataset).

*What was already seen of the held-out cycles:* duration, discharged charge, temperature range, largest charging current, first voltage. No estimator or voltage model was run on them.

This is one cell. The split separates load profiles, not cells. Part O covers other cells.

## Part O: ageing and transfer to other cells (Oxford dataset, 8 cells of 740 mAh)

Model from cell 1 when new. Development: cells 1 and 2. **Held out: cells 3 to 8**, all check-ups. Of these cells, only the number of check-ups and the first and last capacity were seen, and that no file has a gap.
Each check-up scores a 1C discharge, with a start value of 80 % instead of 100 %. A check-up is excluded if a test has a gap above 90 s. Settings: `configs/oxford_benchmark.json`.

There are no drive cycles with recorded current in the check-ups, so Part O tests constant current only.

## Reference

SOC is **not measured**. It is counted charge divided by a reference capacity, starting at 100 % after a full charge:

- LG: capacity of the C/20 discharge at 25 °C, for all temperatures. 0 % therefore means "empty at 25 °C and C/20", and a cold cell reaches its voltage limit above 0 %.
- Oxford: capacity of the slow discharge of the same check-up.

"Coulomb counting" without added sensor errors is the reference itself. Its error is zero by definition and is no result.

## Metrics

SOC RMSE, mean absolute and largest error in percentage points (pp) after the first 600 s; time until the error stays within 5 pp; share of time in which the reference lies inside the estimated 95 % interval;
voltage RMSE in mV, for the filter (prediction before the update) and for the model alone with the reference SOC (above 10 % SOC); run time per step. Every cycle has the same weight.

"Sensor errors" means: 100 mA current offset, 1 % gain error, 20 mA noise, 2 mV voltage noise, 1 mV resolution. These errors are simulated and added to the measured signals.

## Hypotheses

* **H1** At 0 °C and below, a model with temperature-dependent parameters at least halves the SOC error of the 25 °C model.
* **H2** The UKF is not better than the EKF by more than 0.2 pp, neither with clean signals nor with sensor errors and a wrong start.
* **H3** An estimated resistance factor lowers the error with clean signals, but not with the current offset of the "sensor errors" case.
* **H4** At constant current, estimating the resistance of an aged cell online is worse than doing nothing, because resistance and SOC cannot be told apart.
* **H5** Updating the capacity from a partial slow discharge gives a lower SOC error than estimating resistance and capacity online.

## Acceptance criteria

| | Criterion | Threshold |
|---|---|---|
| L1 | EKF, clean, mean RMSE; and at each of the four temperatures | ≤ 1.5 pp; ≤ 2.5 pp |
| L2 | EKF, sensor errors and wrong start (70 % instead of 100 %), mean RMSE; worst cycle | ≤ 2.0 pp; ≤ 4.0 pp |
| L3 | same case: median time to stay within 5 pp; cycles that never do | ≤ 600 s; 0 |
| L4 | coverage in L1 and L2 | ≥ 0.90 each |
| L5 | voltage RMSE of the model alone, mean over cycles | ≤ 40 mV |
| L6 | RMSE with sensor errors and a correct start: EKF lower than Coulomb counting at each temperature | yes |
| L7 | EKF, clean, mean RMSE at -20 and 40 °C | ≤ 2.5 pp |
| L8 | EKF with a capacity 10 % too high, mean RMSE | ≤ 3.5 pp |
| O1 | capacity update: mean RMSE | ≤ 1.5 pp |
| O2 | capacity update: mean absolute capacity error | ≤ 2.5 % |
| O3 | capacity update better than the model of the fresh cell, in each cell | yes |
| X1 | steps with NaN or a negative variance | 0 |

**Which estimator is recommended:** the EKF, unless a more complicated one is better by at least 0.3 pp in both L1 and L2.

## Commands

```bash
python scripts/run_lg_benchmark.py --split heldout --out results/lg_heldout.json
python scripts/run_oxford_benchmark.py --split heldout --out results/oxford_heldout.json
```
