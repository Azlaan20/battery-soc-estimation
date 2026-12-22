"""Reproduce every figure and number in the README.

    python scripts/run_experiments.py --out docs/figures

Runs in well under a minute.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from socest import (
    EKF,
    UKF,
    CellParams,
    coulomb_counting,
    drive_cycle_current,
    hppc_profile,
    identify_hppc,
    measure,
    run,
    simulate,
)

plt.rcParams.update({"figure.dpi": 120, "font.size": 9, "axes.grid": True, "grid.alpha": 0.3})
DT, Z0_TRUE, Z0_GUESS = 1.0, 0.95, 0.65


def metrics(t, est, truth, skip_s=600):
    err = est - truth
    m = t > skip_s
    outside = np.where(np.abs(err) > 0.02)[0]
    if not len(outside):
        settle = 0.0
    elif outside[-1] + 1 < len(t):
        settle = float(t[outside[-1] + 1])
    else:
        settle = None  # still outside the band at the end of the run
    return {
        "rmse_pct": round(100 * float(np.sqrt(np.mean(err[m] ** 2))), 3),
        "max_abs_pct": round(100 * float(np.abs(err[m]).max()), 3),
        "final_pct": round(100 * float(err[-1]), 3),
        "settling_time_2pct_s": settle,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/figures")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    res = {}

    # ---------------------------------------------------------------- identification
    true_cell = CellParams()
    i_h, marks = hppc_profile(true_cell.capacity_ah, DT)
    _, _, _, v_h = simulate(true_cell, i_h, DT, 1.0)
    i_hm, v_hm = measure(i_h, v_h, seed=0)
    i_hm = i_h + np.random.default_rng(10).normal(0, 0.005, len(i_h))  # calibrated lab cycler
    hp = identify_hppc(i_hm, v_hm, marks, true_cell.capacity_ah, DT)
    ident = hp.params

    zz = np.linspace(0.1, 0.95, 200)
    res["identification"] = {
        "ocv_max_error_mv_10_to_95pct": round(1e3 * float(np.abs(ident.ocv(zz) - true_cell.ocv(zz)).max()), 2),
        "relaxation_fit_rmse_mv": round(float(hp.fit_rmse_mv.mean()), 2),
        "max_rel_error_pct": {
            name: round(
                100
                * float(
                    np.max(
                        np.abs(np.array([ident.at(z)[j] / true_cell.at(z)[j] - 1 for z in np.linspace(0.2, 0.95, 16)]))
                    )
                ),
                1,
            )
            for j, name in enumerate(["R0", "R1", "tau1", "R2", "tau2"])
        },
    }

    fig, ax = plt.subplots(1, 3, figsize=(11, 3.2))
    th = np.arange(len(v_hm)) * DT / 3600
    ax[0].plot(th, v_hm, lw=0.6)
    ax[0].set_xlabel("time [h]")
    ax[0].set_ylabel("voltage [V]")
    ax[0].set_title("Simulated HPPC test (measured voltage)")
    z_all = np.linspace(0, 1, 300)
    ax[1].plot(z_all, true_cell.ocv(z_all), "k", lw=1.5, label="true OCV")
    ax[1].plot(z_all, ident.ocv(z_all), "--", color="tab:red", label="identified OCV")
    ax[1].plot(ident.ocv_soc, ident.ocv_v, "o", ms=4, color="tab:red")
    ax[1].set_xlabel("SOC")
    ax[1].set_ylabel("OCV [V]")
    ax[1].legend(fontsize=8)
    ax[1].set_title("Open-circuit voltage")
    for j, (name, c) in enumerate([("R0", "tab:blue"), ("R1", "tab:orange"), ("R2", "tab:green")]):
        jj = {"R0": 0, "R1": 1, "R2": 3}[name]
        ax[2].plot(z_all, [1e3 * true_cell.at(z)[jj] for z in z_all], color=c, lw=1.2, label=f"{name} true")
        tab = {"R0": ident.r0, "R1": ident.r1, "R2": ident.r2}[name]
        ax[2].plot(ident.soc_grid, 1e3 * tab, "o--", color=c, ms=4, lw=0.8, label=f"{name} identified")
    ax[2].set_xlabel("SOC")
    ax[2].set_ylabel("resistance [mΩ]")
    ax[2].set_title("2RC parameters vs. SOC")
    ax[2].legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(out / "identification.png")
    plt.close(fig)

    # ---------------------------------------------------------------- drive cycle
    t, speed, i_true = drive_cycle_current(true_cell.capacity_ah, dt=DT, seed=0)
    scen = {"fresh": true_cell, "aged": true_cell.aged(capacity_fade=0.10, resistance_growth=0.5)}
    runs = {}
    for name, cell in scen.items():
        z, _, _, v = simulate(cell, i_true, DT, Z0_TRUE)
        i_m, v_m = measure(i_true, v, seed=1)
        est = {
            "Coulomb counting (start 65 %)": coulomb_counting(i_m, DT, Z0_GUESS, ident.capacity_ah),
            "Coulomb counting (perfect start)": coulomb_counting(i_m, DT, Z0_TRUE, ident.capacity_ah),
        }
        r_ekf = run(EKF(ident, Z0_GUESS, DT), i_m, v_m)
        r_ukf = run(UKF(ident, Z0_GUESS, DT), i_m, v_m)
        r_aekf = run(EKF(ident, Z0_GUESS, DT, adaptive=True), i_m, v_m)
        est["EKF"], est["UKF"], est["Adaptive EKF (R scaling)"] = r_ekf.x[:, 0], r_ukf.x[:, 0], r_aekf.x[:, 0]
        res[f"soc_{name}_cell"] = {k: metrics(t, e, z) for k, e in est.items()}
        res[f"soc_{name}_cell"]["Adaptive EKF (R scaling)"]["resistance_factor_end"] = round(float(r_aekf.x[-1, 3]), 3)
        res[f"soc_{name}_cell"]["EKF"]["voltage_rmse_mv"] = round(
            1e3 * float(np.sqrt(np.mean(r_ekf.innov[t > 600] ** 2))), 2
        )
        res[f"soc_{name}_cell"]["Adaptive EKF (R scaling)"]["voltage_rmse_mv"] = round(
            1e3 * float(np.sqrt(np.mean(r_aekf.innov[t > 600] ** 2))), 2
        )
        for key, r_ in (("EKF", r_ekf), ("Adaptive EKF (R scaling)", r_aekf)):
            frac = np.mean(np.abs(r_.x[:, 0] - z)[t > 600] <= 3 * r_.sd[t > 600, 0])
            res[f"soc_{name}_cell"][key]["fraction_inside_3sigma"] = round(float(frac), 3)
        runs[name] = (z, v, i_m, v_m, est, r_ekf, r_aekf)

    # drive-cycle overview
    z, v, i_m, v_m, est, r_ekf, _ = runs["fresh"]
    fig, ax = plt.subplots(3, 1, figsize=(9, 5.6), sharex=True)
    w = (t > 3000) & (t < 4200)
    ax[0].plot(t[w], speed[w] * 3.6, lw=0.9)
    ax[0].set_ylabel("speed [km/h]")
    ax[1].plot(t[w], i_true[w], lw=0.8, color="tab:orange")
    ax[1].set_ylabel("cell current [A]")
    v_pred = v_m - r_ekf.innov
    ax[2].plot(t[w], v_m[w], lw=0.9, color="k", label="measured")
    ax[2].plot(t[w], v_pred[w], "--", lw=0.9, color="tab:red", label="EKF predicted (a priori)")
    ax[2].set_ylabel("voltage [V]")
    ax[2].set_xlabel("time [s]")
    ax[2].legend(fontsize=8)
    fig.suptitle("Synthetic EV drive cycle (20 min excerpt, one cell of a 108s48p pack)", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "drive_cycle.png")
    plt.close(fig)

    # SOC on the fresh cell
    fig, ax = plt.subplots(2, 1, figsize=(9, 5.6), sharex=True, gridspec_kw={"height_ratios": [1.4, 1]})
    th = t / 3600
    ax[0].plot(th, 100 * z, "k", lw=1.8, label="true SOC")
    for (name, e), st in zip(est.items(), [":", "-.", "-", "--", "-"]):
        if name.startswith("Adaptive"):
            continue
        ax[0].plot(th, 100 * e, st, lw=1.1, label=name)
    ax[0].set_ylabel("SOC [%]")
    ax[0].legend(fontsize=7, ncol=2)
    ax[0].set_title("Fresh cell, initial guess 65 % (true 95 %), 20 mA current-sensor offset")
    err = 100 * (r_ekf.x[:, 0] - z)
    ax[1].plot(th, err, color="tab:green", lw=1, label="EKF error")
    ax[1].fill_between(th, -300 * r_ekf.sd[:, 0], 300 * r_ekf.sd[:, 0], color="tab:green", alpha=0.15, label="EKF ±3σ")
    ax[1].plot(th, 100 * (est["UKF"] - z), "--", color="tab:red", lw=1, label="UKF error")
    ax[1].plot(
        th,
        100 * (est["Coulomb counting (perfect start)"] - z),
        ":",
        color="tab:purple",
        lw=1.2,
        label="Coulomb counting, perfect start",
    )
    ax[1].set_ylim(-3, 3)
    ax[1].set_ylabel("SOC error [%-pts]")
    ax[1].set_xlabel("time [h]")
    ax[1].legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(out / "soc_fresh_cell.png")
    plt.close(fig)

    # aged cell
    z, v, i_m, v_m, est, r_ekf, r_aekf = runs["aged"]
    fig, ax = plt.subplots(2, 1, figsize=(9, 4.8), sharex=True)
    ax[0].plot(th, 100 * (est["EKF"] - z), lw=1, label="EKF (fresh-cell model)")
    ax[0].plot(th, 100 * (est["Adaptive EKF (R scaling)"] - z), lw=1, label="adaptive EKF")
    ax[0].plot(
        th, 100 * (est["Coulomb counting (perfect start)"] - z), ":", lw=1.2, label="Coulomb counting, perfect start"
    )
    ax[0].set_ylim(-3, 3)
    ax[0].set_ylabel("SOC error [%-pts]")
    ax[0].legend(fontsize=7, ncol=3)
    ax[0].set_title("Aged cell: −10 % capacity, +50 % resistance; estimators use the fresh-cell model")
    ax[1].plot(th, r_aekf.x[:, 3], color="tab:orange", label="estimated resistance factor k")
    ax[1].fill_between(
        th, r_aekf.x[:, 3] - 2 * r_aekf.sd[:, 3], r_aekf.x[:, 3] + 2 * r_aekf.sd[:, 3], color="tab:orange", alpha=0.2
    )
    ax[1].axhline(1.5, color="k", lw=1, ls="--", label="true factor 1.5")
    ax[1].set_ylim(0.5, 2.0)
    ax[1].set_ylabel("k")
    ax[1].set_xlabel("time [h]")
    ax[1].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(out / "soc_aged_cell.png")
    plt.close(fig)

    # robustness to the initial guess
    z, v, i_m, v_m, *_ = runs["fresh"]
    guesses = np.linspace(0.05, 1.0, 20)
    rob = {"EKF": [], "UKF": []}
    for g in guesses:
        for name, cls in (("EKF", EKF), ("UKF", UKF)):
            r = run(cls(ident, float(g), DT), i_m[:1800], v_m[:1800])
            rob[name].append(100 * abs(r.x[-1, 0] - z[1799]))
    res["initial_guess_sweep_error_after_30min_pct"] = {
        k: {"max": round(float(np.max(v_)), 3), "mean": round(float(np.mean(v_)), 3)} for k, v_ in rob.items()
    }

    (out / "results.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
