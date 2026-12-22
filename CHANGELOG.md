# Changelog

## 0.3.0 (December 2026)

### Added
- Resistance that falls with current, and one joint fit to driving profiles at all temperatures. The old model is the default and gives the old results exactly
- Reader for the Panasonic 18650PF data, second protocol with a fingerprint of code and settings, one held-out score, comparison with the old model
- Script that checks the criteria and gives intervals

### Result
- On a new cell the plain EKF meets 8 of 9 criteria. Missed: coverage with sensor errors (0.86 instead of 0.90). The first result on the LG cell (0 of 8) stays as it is

## 0.2.1 (December 2026)

### Security
- Python 3.11 is now the oldest supported version. Python 3.10 reached its end of life, and the last Pillow release for it has known vulnerabilities. The other pinned versions are unchanged.
- Code scanning with CodeQL and monthly dependency updates

## 0.2.0 (December 2026)

### Added
- Readers for the LG 18650HG2 and Oxford ageing datasets, download script with checksums, small test extract
- Identification from a measured slow cycle and pulse tests, parameters over temperature
- Benchmarks with fixed splits, hypotheses and thresholds, held-out results and figures
- Load-dependent measurement noise, optional capacity state, capacity update from a partial slow discharge
- Added sensor errors, coverage and convergence metrics
- Lock file, type check, format check, coverage limit, comparison of the original results and dependency audit in CI

### Changed
- `ruff format` applied to all files. Defaults are unchanged, and `docs/figures/results.json` is reproduced exactly.

### Known result
- The plain EKF missed all eight limits on the LG cell, see `docs/EVALUATION.md`.

## 0.1.0 (December 2026)

- 2RC model, HPPC identification, coulomb counting, EKF, UKF and adaptive EKF on a simulated cell
