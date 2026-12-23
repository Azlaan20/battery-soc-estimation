"""Figures of the third and fourth protocol, drawn from the stored result files only.

python scripts/plot_samsung.py --out docs/figures/measured
python scripts/plot_samsung.py --cell turnigy --out docs/figures/measured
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
FILTERS = (
    ("ekf", "plain EKF", "#D55E00", "s"),
    ("ekf_offset", "with current offset", "#0072B2", "o"),
    ("ekf_fading", "with fading model errors", "#009E73", "^"),
)
CELLS = {
    "samsung": ("Samsung 30T", (-20, -10, 0, 10, 25, 40), FILTERS[:2]),
    "turnigy": ("Turnigy Graphene", (-10, 0, 10, 25, 40), FILTERS),
}
PANELS = (
    ("rmse_pp", 1.0, "SOC RMSE [percentage points]", 2.0, "limit for the\nmean, 2.0 pp"),
    ("coverage95", 100.0, "true value inside the 95 % band [%]", 90.0, "limit for the\nmean, 90 %"),
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "figures" / "measured")
    ap.add_argument("--cell", choices=list(CELLS), default="samsung")
    a = ap.parse_args()
    title_cell, temps, filters = CELLS[a.cell]
    rows = json.loads((ROOT / "results" / f"{a.cell}_heldout.json").read_text())["cycles"]
    plt.rcParams.update({"figure.dpi": 120, "font.size": 9, "legend.frameon": False})
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 3.7))
    for ax, (key, scale, label, limit, note) in zip(axes, PANELS):
        for k, (name, title, color, mark) in enumerate(filters):
            for j, t in enumerate(temps):
                pick = ("sensor_errors_wrong_start", name, t)
                v = [scale * r[key] for r in rows if (r["scenario"], r["estimator"], r["temperature"]) == pick]
                x = j + 0.27 * (k - (len(filters) - 1) / 2)
                ax.plot(
                    np.full(len(v), x), v, mark, ms=4.5, color=color, alpha=0.55, mew=0, label=title if j == 0 else None
                )
                ax.plot([x - 0.11, x + 0.11], [np.mean(v)] * 2, color=color, lw=2.2)
        main = [j for j, t in enumerate(temps) if -10 <= t <= 25]
        ax.plot([main[0] - 0.4, main[-1] + 0.4], [limit] * 2, "--", color="0.45", lw=1)
        ax.text(len(temps) - 0.5, limit, note, fontsize=7, color="0.35", va="center")
        ax.set_xticks(range(len(temps)), [str(t) for t in temps])
        ax.set(xlabel="chamber temperature [°C]", ylabel=label, xlim=(-0.5, len(temps) + 0.4))
        ax.grid(axis="y", alpha=0.3)
        ax.set_ylim(bottom=0)
    if len(filters) > 2:  # room for the longer legend
        axes[0].set_ylim(top=1.3 * axes[0].get_ylim()[1])
    axes[0].legend(loc="upper right", fontsize=8)
    fig.suptitle(f"{title_cell}, held-out cycles, added sensor errors and wrong start", fontsize=10)
    fig.tight_layout()
    fig.savefig(a.out / f"{a.cell}.png")


if __name__ == "__main__":
    main()
