"""Figures of the measured-data evaluation, drawn from the result files and one recorded cycle.

python scripts/plot_measured.py --data-dir data/lg --out docs/figures/measured
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from run_lg_benchmark import ROOT, ZIP

from socest import EKF, Tuning, coulomb_counting
from socest.datasets import LGArchive
from socest.lab import SensorFault, run_lab
from socest.thermal import ThermalModel

plt.rcParams.update({"figure.dpi": 120, "font.size": 9, "axes.grid": True, "grid.alpha": 0.3})
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False})
BLUE, ORANGE, GREEN, GREY = "#0072B2", "#D55E00", "#009E73", "0.55"
TEMPS = (-20, -10, 0, 10, 25, 40)


def save(fig, out: Path, name: str) -> None:
    fig.tight_layout()
    fig.savefig(out / f"{name}.png")
    plt.close(fig)


def fig_identification(model: ThermalModel, out: Path) -> None:
    fig, ax = plt.subplots(1, 3, figsize=(10.5, 3.3))
    s = model.sets[0]
    ax[0].plot(100 * s.ocv_soc, s.ocv_v, color="k", lw=1.4)
    ax[0].set(xlabel="SOC [%]", ylabel="OCV [V]", title="OCV from the C/20 cycle at 25 °C")
    shades = plt.cm.Blues(np.linspace(0.95, 0.35, len(TEMPS)))
    for t, p, c in zip(TEMPS, model.sets, shades):
        ax[1].plot(100 * p.soc_grid, 1e3 * p.r0, "o-", ms=3, lw=1.2, color=c, label=f"{t} °C")
        ax[2].plot(100 * p.soc_grid, 1e3 * (p.r1 + p.r2), "o-", ms=3, lw=1.2, color=c)
    ax[1].set(xlabel="SOC [%]", ylabel="R0 [mΩ]", yscale="log", title="Series resistance")
    ax[2].set(xlabel="SOC [%]", ylabel="R1 + R2 [mΩ]", yscale="log", title="Slow resistances")
    ax[1].set_ylim(15, 450)
    ax[1].legend(fontsize=7, ncol=2, title="chamber", title_fontsize=7, loc="upper right")
    save(fig, out, "identification")


def fig_temperature(held: dict, out: Path) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(9.8, 3.9), sharey=True)
    rng = np.random.default_rng(0)
    for a, sc, title in ((ax[0], "clean", "measured signals"), (ax[1], "sensor_errors", "with added sensor errors")):
        shown = [("ekf_25degC_model", "EKF, 25 °C model", ORANGE, "s"), ("ekf", "EKF", BLUE, "o")]
        shown.append(("ekf_adaptive_resistance", "adaptive EKF", GREEN, "D"))
        if sc == "sensor_errors":
            shown.insert(0, ("coulomb_counting", "Coulomb counting", GREY, "^"))
        for k, (e, label, c, mark) in enumerate(shown):
            r = [x for x in held["cycles"] if x["scenario"] == sc and x["estimator"] == e]
            pos = np.array([TEMPS.index(x["temperature"]) for x in r]) + 0.22 * (k - (len(shown) - 1) / 2)
            v = [x["rmse_pp"] for x in r]
            a.plot(pos + rng.uniform(-0.05, 0.05, len(r)), v, mark, ms=4.5, color=c, alpha=0.8, label=label, lw=0)
        a.set_xticks(range(len(TEMPS)), [str(t) for t in TEMPS])
        a.set(xlabel="chamber temperature [°C]", title=title, yscale="log")
        a.set_yticks([0.3, 1, 3, 10, 30], ["0.3", "1", "3", "10", "30"])
        a.legend(fontsize=7, loc="upper right")
        a.set_ylim(0.15, 90)
    ax[0].set_ylabel("SOC RMSE [percentage points]")
    save(fig, out, "temperature")


def fig_cycle(conf: dict, model: ThermalModel, data_dir: Path, out: Path, temperature=0, cycle="US06") -> None:
    rec = LGArchive(data_dir / ZIP).load(temperature, cycle)
    q = model.sets[0].capacity_ah
    ref = 100 * rec.soc(q)
    sc = conf["scenarios"]["sensor_errors_wrong_start"]
    seen = SensorFault(**sc["fault"]).apply(rec, seed=1)
    run = run_lab(EKF(model.at(23.9), sc["start_soc"], rec.dt, Tuning(**conf["tuning"])), seen, model)
    adaptive = run_lab(
        EKF(model.at(23.9), sc["start_soc"], rec.dt, Tuning(**conf["tuning"]), adaptive=True), seen, model
    )
    soc, sd, t = 100 * run.soc, 100 * run.soc_sd, rec.t / 60
    fig, ax = plt.subplots(3, 1, figsize=(8.6, 6), sharex=True, gridspec_kw={"height_ratios": [1, 1.4, 1.1]})
    ax[0].plot(t, rec.current, color=GREY, lw=0.6)
    ax[0].set(
        ylabel="current [A]", title=f"Held-out cycle {cycle} at {temperature} °C, start value 70 %, sensor errors added"
    )
    ax[1].plot(t, ref, color="k", lw=1.5, label="reference (counted charge)")
    ax[1].fill_between(t, soc - 1.96 * sd, soc + 1.96 * sd, color=BLUE, alpha=0.15, lw=0, label="EKF, 95 % interval")
    ax[1].plot(t, soc, "--", color=BLUE, lw=1.2, label="EKF")
    ax[1].plot(t, 100 * adaptive.soc, "-.", color=GREEN, lw=1.2, label="adaptive EKF")
    cc = 100 * coulomb_counting(seen.current, rec.dt, sc["start_soc"], q)
    ax[1].plot(t, cc, ":", color=ORANGE, lw=1.5, label="Coulomb counting")
    ax[1].set(ylabel="SOC [%]", ylim=(-15, 108))
    ax[1].legend(fontsize=7, loc="lower left")
    ax[2].plot(t, soc - ref, "--", color=BLUE, lw=1.2)
    ax[2].plot(t, 100 * adaptive.soc - ref, "-.", color=GREEN, lw=1.2)
    ax[2].axhline(0, color="k", lw=0.8)
    ax[2].set(ylabel="error [pp]", xlabel="time [min]", ylim=(-6, 6), xlim=(0, t[-1]))
    save(fig, out, "heldout_cycle")


def fig_ageing(held: dict, out: Path) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(9.4, 3.6))
    shown = (
        ("online_resistance", "resistance online", GREY, "^"),
        ("fresh_cell_model", "model of the fresh cell", ORANGE, "s"),
        ("online_resistance_and_capacity", "resistance and capacity online", GREEN, "D"),
        ("capacity_update", "capacity update", BLUE, "o"),
    )
    for e, label, c, mark in shown:
        r = [x for x in held["checkups"] if x["estimator"] == e]
        health = [100 * x["state_of_health"] for x in r]
        ax[0].plot(health, [x["rmse_pp"] for x in r], mark, ms=3, color=c, alpha=0.7, label=label)
        if e in ("capacity_update", "online_resistance_and_capacity"):
            ax[1].plot(health, [x["capacity_error_percent"] for x in r], mark, ms=3, color=c, alpha=0.7, label=label)
    ax[0].set(ylabel="SOC RMSE [percentage points]", ylim=(0, None))
    ax[1].set(ylabel="capacity error [%]")
    ax[1].axhline(0, color="k", lw=0.8)
    for a in ax:
        a.set(xlabel="capacity left [% of the first check-up]")
        a.invert_xaxis()
        a.legend(fontsize=7, loc="upper left")
    ax[0].set_title("Cells 3 to 8, 1C discharge", fontsize=9)
    ax[1].set_title("Estimated capacity at the end of the test", fontsize=9)
    save(fig, out, "ageing")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "lg")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "figures" / "measured")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    read = lambda p: json.loads((ROOT / p).read_text())
    model = ThermalModel.from_dict(read("results/lg_model.json"))
    fig_identification(model, a.out)
    fig_temperature(read("results/lg_heldout.json"), a.out)
    fig_ageing(read("results/oxford_heldout.json"), a.out)
    if (a.data_dir / ZIP).exists():
        fig_cycle(read("configs/lg_benchmark.json"), model, a.data_dir, a.out)
    else:
        print(f"{a.data_dir / ZIP} not found: the figure of the recorded cycle is skipped")


if __name__ == "__main__":
    main()
