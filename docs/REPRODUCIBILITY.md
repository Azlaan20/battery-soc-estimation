# Reproducibility

Tested with Python 3.11 and 3.12 on Ubuntu (CI) and 3.11 on Windows 11.

```bash
git clone https://github.com/Azlaan20/battery-soc-estimation.git
cd battery-soc-estimation
pip install -r requirements-lock.txt && pip install --no-deps -e .   # exact versions
pytest -q
```

| Part | Command | Time on the test laptop |
|---|---|---|
| Original results | `python scripts/run_experiments.py --out out` | 30 s |
| compare | `python scripts/check_results.py out/results.json docs/figures/results.json --rel 0.001 --abs 0.0001` | - |
| Data | `python scripts/download_data.py` | 770 MB |
| LG cell, held out | `python scripts/run_lg_benchmark.py --split heldout --out out/lg.json` | 7 minutes, 7 processes |
| compare | `python scripts/check_results.py out/lg.json results/lg_heldout.json --skip step_us` | - |
| Oxford cells, held out | `python scripts/run_oxford_benchmark.py --split heldout --out out/oxford.json` | 8 minutes, 4 processes |
| the same, small | add `--every 10` | 1 minute |
| compare the full run | `python scripts/check_results.py out/oxford.json results/oxford_heldout.json` | - |
| Panasonic cell, held out | the two commands at the end of [PROTOCOL_V2.md](PROTOCOL_V2.md) | 10 minutes each, 10 processes |
| criteria | `python scripts/evaluate_v2.py results/panasonic_heldout.json results/panasonic_heldout_v1_model.json` | 1 s |
| Samsung cell, held out | the commands at the end of [PROTOCOL_V3.md](PROTOCOL_V3.md) | not timed on a quiet computer |
| Turnigy cell, held out | the commands at the end of [PROTOCOL_V4.md](PROTOCOL_V4.md) | about 45 minutes, 4 to 5 processes, computer in use |
| files unchanged since the freeze | `python scripts/freeze.py` | 1 s |
| Figures | `python scripts/plot_measured.py` | 10 s |

Both benchmarks ran at the same time for these times. `--save-model FILE` writes the identified parameters (`results/lg_model.json`).

CI runs the tests, which include identification and filtering on an extract of the LG data, and the original results. The full benchmarks run locally.

Added noise has a fixed seed. Repeating a run reproduces the stored result. It is not a new held-out test, because these data have now been seen.

*Troubleshooting:* if a file is not found, pass `--data-dir`. If a checksum differs, delete the file and download it again. If memory is short, reduce `--workers`.
