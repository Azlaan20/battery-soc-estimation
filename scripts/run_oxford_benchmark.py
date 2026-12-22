"""SOC of ageing cells: does a model of one fresh cell carry over to other cells and to their whole life?

    python scripts/run_oxford_benchmark.py --split development --out out/oxford_dev.json
    python scripts/run_oxford_benchmark.py --split heldout --out results/oxford_heldout.json

Each check-up holds a 1C discharge (scored) and a slow discharge (reference capacity). See docs/PROTOCOL.md.
"""

from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from socest import EKF, Tuning
from socest.ageing import identify_constant_current, update_capacity, with_capacity
from socest.datasets import OxfordDataset
from socest.lab import run_lab, soc_metrics

ROOT = Path(__file__).resolve().parents[1]
FILE = "Oxford_Battery_Degradation_Dataset_1.mat"


def run_cell(args) -> list[dict]:
    path, conf, cell, every, part = args
    data = OxfordDataset(path)
    c0, k0 = conf["identification"]["cell"], conf["identification"]["cycle"]
    fresh_slow = data.load(c0, k0, "OCVdc")
    model = identify_constant_current(data.load(c0, k0, "C1dc"), fresh_slow, data.load(c0, k0, "OCVch"))
    rows = []
    for cycle in data.checkups(cell)[::every][part::2]:
        try:
            load, slow = data.load(cell, cycle, "C1dc"), data.load(cell, cycle, "OCVdc")
            updated = update_capacity(fresh_slow, slow, model.capacity_ah, *conf["window_v"])
        except (KeyError, ValueError) as e:  # interrupted or missing test: reported, not repaired
            rows.append({"cell": cell, "cycle": cycle, "excluded": str(e)})
            continue
        capacity = float(slow.discharged_ah[-1])
        ref = load.soc(capacity)
        for name, e in conf["estimators"].items():
            p = with_capacity(model, updated) if e.get("capacity") == "update" else model
            online = e.get("capacity_state", False)
            f = EKF(p, conf["start_soc"], load.dt, Tuning(**conf["tuning"]), e.get("adaptive", False), online)
            r = run_lab(f, load)
            m = soc_metrics(load.t, r.soc, ref, r.soc_sd)
            m |= {"cell": cell, "cycle": cycle, "estimator": name, "capacity_ah": capacity}
            m["state_of_health"] = capacity / data.capacity_ah(cell, data.checkups(cell)[0])
            m["voltage_rmse_mv"] = float(1e3 * np.sqrt(np.mean(r.voltage_error[load.t >= 600] ** 2)))
            m["invalid_steps"] = int(np.sum(~r.valid))
            estimate = p.capacity_ah / float(r.x[-1, 4]) if online else p.capacity_ah
            m["capacity_error_percent"] = 100 * (estimate / capacity - 1)
            rows.append(m)
    return rows


def summarise(rows: list[dict], estimators) -> dict:
    out: dict = {}
    for e in estimators:
        sel = [r for r in rows if r["estimator"] == e]
        old = [r for r in sel if r["state_of_health"] < 0.85]
        out[e] = {
            "checkups": len(sel),
            "rmse_pp": float(np.mean([r["rmse_pp"] for r in sel])),
            "rmse_pp_below_85_percent_health": float(np.mean([r["rmse_pp"] for r in old])) if old else None,
            "rmse_pp_worst": max(r["rmse_pp"] for r in sel),
            "max_pp_worst": max(r["max_pp"] for r in sel),
            "capacity_error_percent_mean_abs": float(np.mean([abs(r["capacity_error_percent"]) for r in sel])),
            "capacity_error_percent_max_abs": max(abs(r["capacity_error_percent"]) for r in sel),
            "invalid_steps": sum(r["invalid_steps"] for r in sel),
            "rmse_pp_by_cell": {
                str(c): float(np.mean([r["rmse_pp"] for r in sel if r["cell"] == c]))
                for c in dict.fromkeys(r["cell"] for r in sel)
            },
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "oxford")
    ap.add_argument("--config", type=Path, default=ROOT / "configs" / "oxford_benchmark.json")
    ap.add_argument("--split", choices=["development", "heldout"], required=True)
    ap.add_argument("--every", type=int, default=1, help="use every n-th check-up")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    conf = json.loads(a.config.read_text())
    jobs = [(a.data_dir / FILE, conf, c, a.every, p) for c in conf["splits"][a.split] for p in (0, 1)]
    with ProcessPoolExecutor(a.workers) as pool:
        rows = [r for part in pool.map(run_cell, jobs) for r in part]
    rows.sort(key=lambda r: (r["cell"], r["cycle"]))
    excluded = [r for r in rows if "excluded" in r]
    rows = [r for r in rows if "excluded" not in r]
    res = {"split": a.split, "summary": summarise(rows, conf["estimators"]), "excluded": excluded, "checkups": rows}
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=1).replace("Infinity", "null") + "\n", newline="\n")
    print("excluded:", [(r["cell"], r["cycle"], r["excluded"]) for r in excluded])
    for e, m in res["summary"].items():
        print(e, {k: round(v, 2) for k, v in m.items() if isinstance(v, float)})


if __name__ == "__main__":
    main()
