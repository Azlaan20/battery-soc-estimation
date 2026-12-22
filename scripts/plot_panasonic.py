"""Figure of the second protocol, drawn from the stored result files only.

python scripts/plot_panasonic.py --out docs/figures/measured
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TEMPS = (-20, -10, 0, 10, 25)
CASES = (("clean", "measured signals", 1.5), ("sensor_errors_wrong_start", "added sensor errors, wrong start", 2.0))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "figures" / "measured")
    out = ap.parse_args().out
    names = (
        ("panasonic_heldout_v1_model", "old model", "#D55E00", "s"),
        ("panasonic_heldout", "new model", "#0072B2", "o"),
    )
    data = [json.loads((ROOT / "results" / f"{n}.json").read_text())["cycles"] for n, *_ in names]
    plt.rcParams.update({"figure.dpi": 120, "font.size": 9, "legend.frameon": False})
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 3.7), sharey=True)
    for ax, (scenario, title, limit) in zip(axes, CASES):
        for k, (rows, (_, label, color, mark)) in enumerate(zip(data, names)):
            for j, t in enumerate(TEMPS):
                v = [
                    r["rmse_pp"]
                    for r in rows
                    if (r["scenario"], r["estimator"], r["temperature"]) == (scenario, "ekf", t)
                ]
                x = j + 0.26 * (k - 0.5)
                ax.plot(
                    np.full(len(v), x), v, mark, ms=4.5, color=color, alpha=0.55, mew=0, label=label if j == 0 else None
                )
                ax.plot([x - 0.1, x + 0.1], [np.mean(v)] * 2, color=color, lw=2.2)
        ax.plot([0.6, 4.4], [limit] * 2, "--", color="0.45", lw=1)
        ax.text(4.42, limit, f"limit for the\nmean, {limit} pp", fontsize=7, color="0.35", va="center")
        ax.set_xticks(range(len(TEMPS)), [str(t) for t in TEMPS])
        ax.set(xlabel="chamber temperature [°C]", title=title, xlim=(-0.5, 5.1))
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylim(bottom=0)
    axes[0].set_ylabel("SOC RMSE of the plain EKF [percentage points]")
    axes[0].legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "panasonic.png")


if __name__ == "__main__":
    main()
