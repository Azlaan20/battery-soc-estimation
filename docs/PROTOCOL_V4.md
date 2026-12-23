# Fourth protocol: model errors that last, and a fourth cell

Written and committed before any measurement of the Turnigy cell was opened. Only names and sizes of its files had been seen. The earlier protocols and their results stay as they are. **On the Samsung cell two criteria of the [third protocol](PROTOCOL_V3.md) were missed:** L2 (2.08 pp on average, 5.7 pp in the worst cycle; limits 2.0 and 4.0) and L6 (at -10 °C worse than counting the charge).

## Reason and change

The filter treats every error of the voltage model as noise that is new in each second. In reality the error lasts for minutes: the resistance is wrong by some share, or the open-circuit voltage by some millivolts. The filter was therefore given a large noise, 0.4 V plus three times the overvoltage. That keeps the band honest, but after a wrong start at -10 °C, where the overvoltage is large, the filter hardly listens to the voltage and stays wrong for half an hour.

The new estimator **`ekf_fading`** (`FadingErrorEKF`) carries two such errors as states: a factor on all resistances and a slow voltage error. Both fade back to 1 and 0 with a time constant of 10 minutes, so neither can take over a permanent error. The voltage noise is 0.3 V everywhere. The offset state and the unknown gain error of `ekf_offset` stay.

About 160 settings were compared on 35 cycles that are development cycles or had been scored before (LG 15, Panasonic 8, Samsung development cycles only 12). Mean over cells and temperatures from -10 °C to 25 °C:

| | Clean | Sensor errors | Errors and wrong start | Capacity 10 % too high |
|---|---|---|---|---|
| `ekf_offset`, error in pp | **0.88** | **1.15** | 1.30 | **1.60** |
| `ekf_fading`, error in pp | 0.92 | 1.20 | **1.22** | 1.63 |
| `ekf_offset`, inside the 95 % band | 0.98 | 0.93 | 0.94 | 0.94 |
| `ekf_fading`, inside the 95 % band | 0.97 | 0.93 | 0.95 | 0.93 |
| `ekf_offset`, half width in pp | 2.95 | | 3.21 | |
| `ekf_fading`, half width in pp | 3.00 | | 3.14 | |

The gain is where the criteria were missed: Samsung at -10 °C after a wrong start 4.2 → 2.3 pp, worst cycle 4.7 → 2.8 pp. Elsewhere the new filter is slightly worse. Dependence on temperature for both errors was tried and left out, because it changed almost nothing.

## Data

[Turnigy Graphene 5000mAh 65C](https://doi.org/10.17632/4fx8cjprxm.1), a 5 Ah pouch cell for models and drones, CC BY 4.0, measured by P. Kollmeyer and M. Skells at McMaster University with the same tests. Another maker, format and size than the three cells before. **One cell, one laboratory.**

| | Cycles, at each of 40, 25, 10, 0 and -10 °C |
|---|---|
| Identification | slow cycle at 25 °C, pulse tests, UDDS and Mixed1 |
| **Held out** | **HWFET, LA92, US06, Mixed2 to Mixed8**, 48 cycles (no Mixed2 at 0 °C, no HWFET at 25 °C) |

There is no pulse test at -20 °C, so this temperature is left out. Mixed2 is held out here, because it is missing at 0 °C and could not be used for the identification at every temperature. Two tests exist twice at 25 °C, see below. The rules for damaged logs are those of the third protocol. The identification procedure is unchanged.

**Changed after the first freeze, before any score.** The first start stopped at a hole in a pulse test. After that, time, current and counted charge of all 60 drive logs were checked, and nothing else of the held-out ones. Three logs are damaged, all at 25 °C:

| Log at 25 °C | Damage | Decision |
|---|---|---|
| UDDS, second run | parts stored in the wrong order, 67 minutes missing | first run used, which is complete |
| Mixed1 (identification) | 34 minutes missing after 80 s | taken out |
| HWFET (held out) | 21 minutes missing after 6 s | taken out, by the rule of the third protocol |

**One more log taken out during the run, before any score.** The run stopped at Mixed5 at -10 °C. That log ends after 8 minutes, and the first 10 minutes of a drive are not scored (rule of the first protocol), so nothing of it is left to score. The check above had looked for holes and not for the length. Then the length of all drive logs was read: all others last 89 minutes or more. Held out are therefore **47** cycles and not 48. No result had been shown or stored in readable form, and the filter was not changed.

In the pulse tests at 10, 25 and 40 °C the log misses the first 2 to 6 minutes of each discharge between two pulses, and at -10 °C 27 minutes of a rest. The charge counter shows a constant current of 1.5 A in them, or none. The reader fills the current from it and marks the voltage as unknown, as for the Samsung cell, where the holes had up to 135 s.

## Acceptance criteria

**L1 to L8 and X1 with unchanged limits**, now for `ekf_fading`. L7 covers 40 °C alone. The sensor offset stays at 0.1 A, which is only half as much relative to this larger cell. That makes L6 harder, because counting the charge suffers less.

**H8.** After a wrong start with sensor errors, `ekf_fading` has a lower mean error than `ekf_offset`, and its band is not wider.

The held-out set is scored **once**. Then the new filter also runs on the 53 held-out Samsung cycles. They have been scored before, so that run shows whether the two misses would close. **It is not a fresh test, and the result of the third protocol stays missed.**

```bash
python scripts/download_data.py --only turnigy
python scripts/run_samsung_benchmark.py --cell turnigy --split heldout --out results/turnigy_heldout.json
python scripts/evaluate_v2.py results/turnigy_heldout.json --estimator ekf_fading --out results/turnigy_criteria.json
python scripts/run_samsung_benchmark.py --config configs/samsung_benchmark_v4.json --split heldout --out results/samsung_heldout_v4.json
```
