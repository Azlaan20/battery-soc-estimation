"""Identify the Panasonic 18650PF cell and score SOC estimators on its drive cycles (second protocol).

    python scripts/run_panasonic_benchmark.py --capacity-only
    python scripts/run_panasonic_benchmark.py --split development --out out/panasonic_dev.json
    python scripts/run_panasonic_benchmark.py --split heldout --out results/panasonic_heldout.json

The procedure is the one of run_lg_benchmark.py. Definitions: docs/PROTOCOL_V2.md.
"""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import run_lg_benchmark as base  # first: it limits the number of BLAS threads

from socest.datasets import PanasonicArchive
from socest.datasets.lg import read_meas

ZIP = "wykht8y7tg-1.zip"


def start(path: Path) -> None:
    base._ARCHIVE = PanasonicArchive(path)  # type: ignore[assignment]


def discharge_branch(rec) -> tuple[np.ndarray, np.ndarray]:
    """Voltage of the slow discharge over SOC, normalised to its own charge."""
    k = np.flatnonzero(rec.current > 0.05)
    q = rec.discharged_ah[k[0] : k[-1] + 1]
    return (1 - (q - q[0]) / (q[-1] - q[0]))[::-1], rec.voltage[k[0] : k[-1] + 1][::-1]


def capacities(archive: PanasonicArchive, conf: dict) -> dict[str, dict]:
    """Capacity at the time of each temperature series, from the full charges between the drives.

    A charge fills the cell from a rested voltage. The slow discharge gives the SOC of that voltage, and the counted
    charge divided by the missing SOC is the capacity. The median over all charges of a series counts.
    """
    soc, volt = discharge_branch(archive.load(25, "C20DisCh", 10.0))
    out = {}
    for t, patterns in conf["capacity_from_charges"].items():
        q = []
        for n in sorted(x for x in archive._zip.namelist() if re.search("|".join(patterns), x)):
            m = read_meas(archive._zip.read(n), n)
            k = int(np.flatnonzero(m["Current"] > 0.05)[0])
            z = float(np.interp(m["Voltage"][max(k - 1, 0)], volt, soc))
            q.append(float(m["Ah"][-1] - m["Ah"][k]) / (1 - z))
        out[t] = {"median_ah": float(np.median(q)), "min_ah": min(q), "max_ah": max(q), "charges": len(q)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=base.ROOT / "data" / "panasonic")
    ap.add_argument("--config", type=Path, default=base.ROOT / "configs" / "panasonic_benchmark.json")
    ap.add_argument("--split", choices=["development", "heldout"])
    ap.add_argument("--capacity-only", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    conf = json.loads(a.config.read_text())
    path = a.data_dir / ZIP
    start(path)
    measured = capacities(base.archive(), conf)  # type: ignore[arg-type]
    print(json.dumps(measured, indent=1))
    if a.capacity_only:
        return
    if not a.split:
        ap.error("--split or --capacity-only is needed")
    for t, c in measured.items():
        if abs(c["median_ah"] - conf["capacity_ah"][t]) > 0.002:
            raise SystemExit(f"capacity at {t} degC is {c['median_ah']:.3f} Ah, the frozen setting is different")
    with ProcessPoolExecutor(a.workers, initializer=start, initargs=(path,)) as pool:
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
        "capacity": measured,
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
