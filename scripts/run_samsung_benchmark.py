"""Identify the Samsung INR21700 30T cell and score SOC estimators on its drive cycles (third protocol).

    python scripts/run_samsung_benchmark.py --split development --out out/samsung_dev.json
    python scripts/run_samsung_benchmark.py --split heldout --out results/samsung_heldout.json

The procedure is the one of run_lg_benchmark.py. Definitions: docs/PROTOCOL_V3.md.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import run_lg_benchmark as base  # first: it limits the number of BLAS threads

from socest.datasets import SamsungArchive

ZIP = "9xyvy2njj3-2.zip"


def start(path: Path) -> None:
    base._ARCHIVE = SamsungArchive(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=base.ROOT / "data" / "samsung")
    ap.add_argument("--config", type=Path, default=base.ROOT / "configs" / "samsung_benchmark.json")
    ap.add_argument("--split", choices=["development", "heldout"], required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    conf = json.loads(a.config.read_text())
    start(a.data_dir / ZIP)
    with ProcessPoolExecutor(a.workers, initializer=start, initargs=(a.data_dir / ZIP,)) as pool:
        model, report = base.identify(conf, pool)
        jobs = [
            (g, int(t), c, conf, model.to_dict())
            for g, temps in conf["splits"][a.split].items()
            for t, cycles in temps.items()
            for c in cycles
        ]
        rows = [r for part in pool.map(base.run_case, jobs) for r in part]
    res = {
        "split": a.split,
        "summary": base.summarise(rows),
        "identification": report,
        "model": model.to_dict(),
        "cycles": rows,
    }
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=1).replace("Infinity", "null") + "\n", newline="\n")
    base.show(res["summary"])


if __name__ == "__main__":
    main()
