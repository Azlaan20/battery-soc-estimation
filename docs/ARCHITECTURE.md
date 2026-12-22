# Architecture

```mermaid
flowchart LR
  A[datasets/lg.py, oxford.py] --> B[CellRecord<br>equal steps, discharge positive]
  B -- slow cycle, pulses --> C[identify_lab.py] --> D[thermal.py<br>parameters over temperature]
  B -- current, voltage, temperature --> E[lab.py<br>optional sensor errors]
  D --> F[estimators.py<br>EKF, UKF, adaptive EKF]
  E --> F
  F --> G[lab.py: soc_metrics]
  B -. counted charge = reference SOC .-> G
  B -- slow discharge of an aged cell --> H[ageing.py<br>capacity update] --> F
```

| Part | Task |
|---|---|
| `cell.py`, `identify.py`, `profiles.py`, `sensors.py` | original simulated cell and experiments, unchanged results |
| `datasets/` | read a source file, check it, bring it to equal steps without losing charge |
| `identify_lab.py` | OCV from a slow cycle, R0, R1, R2 and two time constants from pulses |
| `thermal.py` | logarithmic interpolation of the parameters between chamber temperatures |
| `estimators.py` | filters; new options `r_rel` (noise that grows with the load) and `capacity` (needs `adaptive`) |
| `ageing.py` | capacity from part of a slow discharge, model of a cell without pulse data |
| `lab.py` | runs a filter over a record, adds sensor errors, computes metrics |

- **The reference never reaches the filter.** A filter gets current, voltage, temperature and a start value.
- **First sample.** The first voltage only corrects the start value. Later samples predict with the previous current and then correct.
- **Options default to the old behaviour,** so the original experiments give the same numbers.
- **Errors are raised early:** missing files, gaps, unreadable data, unsuitable tests, wrong step size. `run_lab` marks every step with a non-finite value or a negative variance.
