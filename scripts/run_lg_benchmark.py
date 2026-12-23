"""Identify the LG 18650HG2 cell from its pulse tests and score SOC estimators on its drive cycles.

    python scripts/run_lg_benchmark.py --split development --out out/lg_dev.json
    python scripts/run_lg_benchmark.py --split heldout --out results/lg_heldout.json

Splits, scenarios and settings: configs/lg_benchmark.json. Definitions: docs/PROTOCOL.md.
"""

from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from socest import EKF, UKF, FadingErrorEKF, Tuning, coulomb_counting
from socest.datasets import LGArchive
from socest.identify_lab import identify_pulses, ocv_from_slow_cycle, refine_on_cycles, to_params
from socest.lab import SensorFault, open_loop_voltage, run_lab, soc_metrics
from socest.thermal import ThermalModel

ROOT = Path(__file__).resolve().parents[1]
ZIP = "b5mj79w5w9-2.zip"
SKIP = 600.0  # [s] scored separately as convergence
_ARCHIVE: LGArchive | None = None


def start(path: Path) -> None:
    global _ARCHIVE
    _ARCHIVE = LGArchive(path)


def archive() -> LGArchive:
    assert _ARCHIVE is not None
    return _ARCHIVE


def identify_one(args):
    temperature, c, soc, ocv, capacity = args
    rec = archive().load(temperature, "HPPC", c["pulse_dt_s"])
    levels = identify_pulses(rec, soc, ocv, capacity)
    return float(np.median(rec.temperature)), levels, to_params(levels, np.array(c["soc_grid"]), soc, ocv, capacity)


def load_one(args):
    return archive().load(*args)


def identify(conf: dict, pool) -> tuple[ThermalModel, dict]:
    c, known = conf["identification"], conf.get("capacity_ah", {})
    soc, ocv, info = ocv_from_slow_cycle(
        archive().load(*c["ocv_test"], 10.0), discharge_share=c.get("ocv_discharge_share", 0.5)
    )
    q = info["discharge_ah"]
    q0 = max(known.values(), default=q)
    temps, sets, report = [], [], {}
    chamber = c["pulse_temperatures"]
    jobs = [(t, c, soc, ocv, known.get(str(t), q)) for t in chamber]
    for t, (measured, levels, params) in zip(chamber, pool.map(identify_one, jobs)):
        temps.append(measured)
        sets.append(replace(params, capacity_ah=q0))
        report[str(t)] = [{k: round(float(v), 6) for k, v in vars(p).items() if np.isfinite(v)} for p in levels]
    model, out = ThermalModel(np.array(temps), sets), {"slow_cycle": info, "pulse_levels": report}
    if "refine_on_cycles" in c:  # second protocol
        damaged = c.get("damaged_cycles", [])
        cases = [(t, n, conf["dt_s"]) for t in chamber for n in c["refine_on_cycles"] if [t, n] not in damaged]
        records = list(pool.map(load_one, cases))
        model, out["refined_on_cycles"] = refine_on_cycles(model, records, [known.get(str(t), q) for t, _, _ in cases])
    return model, out


def run_case(args) -> list[dict]:
    group, temperature, cycle, conf, model_dict = args
    model = ThermalModel.from_dict(model_dict)
    rec = archive().load(temperature, cycle, conf["dt_s"])
    q = conf.get("capacity_ah", {}).get(str(temperature), model.sets[0].capacity_ah)
    model = ThermalModel(model.temperatures, [replace(s, capacity_ah=q) for s in model.sets])
    ref = rec.soc(q)
    base = {"group": group, "temperature": temperature, "cycle": cycle}
    volt = 1e3 * (rec.voltage - open_loop_voltage(rec, ref, model))
    use = ref > 0.1
    rows = [
        base
        | {
            "scenario": "open_loop",
            "estimator": "model",
            "hours": float(rec.t[-1] / 3600),
            "voltage_rmse_mv": float(np.sqrt(np.mean(volt[use] ** 2))),
            "voltage_bias_mv": float(np.mean(volt[use])),
            "soc_end": float(ref[-1]),
            "mean_cell_temperature": float(rec.temperature.mean()),
        }
    ]
    for name, sc in conf["scenarios"].items():
        seen = SensorFault(**sc.get("fault", {})).apply(rec, seed=1)
        cap = q * sc.get("capacity_factor", 1.0)
        for est in sc.get("only", conf["estimators"]):
            e = conf["estimators"][est]
            if e["kind"] == "coulomb":
                soc = coulomb_counting(seen.current, rec.dt, sc["start_soc"], cap)
                m = soc_metrics(rec.t, soc, ref, None, SKIP)
            else:
                th = ThermalModel(model.temperatures, [replace(s, capacity_ah=cap) for s in model.sets])
                cls = {"ekf": EKF, "ukf": UKF, "fading": FadingErrorEKF}[e["kind"]]
                tu = Tuning(**{**conf["tuning"], **e.get("tuning", {})})
                f = cls(
                    th.at(23.9),
                    sc["start_soc"],
                    rec.dt,
                    tu,
                    adaptive=e.get("adaptive", False),
                    offset=e.get("offset", False),
                )
                r = run_lab(f, seen, th if e["temperature"] else None)
                m = soc_metrics(rec.t, r.soc, ref, r.soc_sd, SKIP)
                m["voltage_rmse_mv"] = float(1e3 * np.sqrt(np.mean(r.voltage_error[rec.t >= SKIP] ** 2)))
                m["invalid_steps"] = int(np.sum(~r.valid))
                m["step_us_median"], m["step_us_p95"] = (float(x) for x in np.percentile(r.step_us, [50, 95]))
                if e.get("adaptive"):
                    m["resistance_factor_end"] = float(r.x[-1, 3])
            rows.append(base | {"scenario": name, "estimator": est} | m)
    return rows


def pool_rows(rows: list[dict]) -> dict:
    """Mean over cycles. Every cycle counts the same, whatever its length."""
    out: dict = {"cycles": len(rows)}
    for k in sorted({k for r in rows for k in r} - {"group", "temperature", "cycle", "scenario", "estimator"}):
        v = np.array([r[k] for r in rows if k in r], float)
        if k.startswith("time_to"):
            out[k] = {"median": float(np.median(v)), "never": int(np.isinf(v).sum())}
        elif k in ("max_pp", "voltage_rmse_mv", "invalid_steps", "rmse_pp"):
            out[k], out[k + "_worst"] = float(np.mean(v)), float(np.max(v))
        else:
            out[k] = float(np.mean(v))
    return out


def summarise(rows: list[dict]) -> dict:
    out: dict = {}
    for g in dict.fromkeys(r["group"] for r in rows):
        for s in dict.fromkeys(r["scenario"] for r in rows):
            for e in dict.fromkeys(r["estimator"] for r in rows if r["scenario"] == s):
                sel = [r for r in rows if (r["group"], r["scenario"], r["estimator"]) == (g, s, e)]
                by_t = dict.fromkeys(r["temperature"] for r in sel)
                m = pool_rows(sel)
                if "rmse_pp" in m:
                    m["rmse_pp_by_temperature"] = {
                        str(t): float(np.mean([r["rmse_pp"] for r in sel if r["temperature"] == t])) for t in by_t
                    }
                out.setdefault(g, {}).setdefault(s, {})[e] = m
    return out


def show(summary: dict) -> None:
    for g, scenarios in summary.items():
        for s, ests in scenarios.items():
            for e, m in ests.items():
                keys = (
                    "rmse_pp",
                    "rmse_pp_worst",
                    "mae_pp",
                    "max_pp_worst",
                    "coverage95",
                    "voltage_rmse_mv",
                    "step_us_median",
                )
                print(g, s, e, {k: round(m[k], 2) for k in keys if k in m}, end=" ")
                print({k: round(v, 2) for k, v in m.get("rmse_pp_by_temperature", {}).items()})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "lg")
    ap.add_argument("--config", type=Path, default=ROOT / "configs" / "lg_benchmark.json")
    ap.add_argument("--split", choices=["development", "heldout"], required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--save-model", type=Path, help="write the identified model to this file")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    conf = json.loads(a.config.read_text())
    start(a.data_dir / ZIP)
    with ProcessPoolExecutor(a.workers, initializer=start, initargs=(a.data_dir / ZIP,)) as pool:
        model, report = identify(conf, pool)
        jobs = [
            (g, int(t), c, conf, model.to_dict())
            for g, temps in conf["splits"][a.split].items()
            for t, cycles in temps.items()
            for c in cycles
        ]
        rows = [r for part in pool.map(run_case, jobs) for r in part]
    res = {"split": a.split, "summary": summarise(rows), "identification": report, "cycles": rows}
    if a.save_model:
        a.save_model.write_text(json.dumps(model.to_dict(), indent=1) + "\n", newline="\n")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=1).replace("Infinity", "null") + "\n", newline="\n")
    show(res["summary"])


if __name__ == "__main__":
    main()
