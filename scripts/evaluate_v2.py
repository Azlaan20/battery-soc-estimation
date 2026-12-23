"""Check the criteria of docs/PROTOCOL_V2.md against a stored result.

python scripts/evaluate_v2.py results/panasonic_heldout.json results/panasonic_heldout_v1_model.json --out results/panasonic_criteria.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

CLEAN, ERRORS, WRONG_START = "clean", "sensor_errors", "sensor_errors_wrong_start"


PRIMARY = "ekf"  # the estimator of the second protocol. The third one names its own with --estimator


def table(path: Path) -> list[dict]:
    return json.loads(path.read_text())["cycles"]


def pick(rows: list[dict], scenario: str, estimator: str, group: str, key: str) -> dict[tuple, float]:
    return {
        (r["temperature"], r["cycle"]): r[key]
        for r in rows
        if (r["scenario"], r["estimator"], r["group"]) == (scenario, estimator, group)
    }


def by_temperature(values: dict[tuple, float]) -> dict[int, float]:
    return {t: float(np.mean([v for k, v in values.items() if k[0] == t])) for t in sorted({k[0] for k in values})}


def interval(values, n: int = 4000) -> list[float]:
    """95 % percentile interval of the mean when whole cycles are drawn again. One cell: it says nothing about others."""
    v = np.array(list(values))
    means = np.random.default_rng(0).choice(v, (n, len(v))).mean(axis=1)
    return [round(float(q), 3) for q in np.percentile(means, [2.5, 97.5])]


def criteria(rows: list[dict], est: str) -> dict[str, dict]:
    def get(scenario, key="rmse_pp", group="main", e=est):
        return pick(rows, scenario, e, group, key)

    def mean(d):
        return float(np.mean(list(d.values())))

    clean, wrong = get(CLEAN), get(WRONG_START)
    temps, stay = by_temperature(clean), get(WRONG_START, "time_to_stay_within_5pp_s")
    never = sum(s is None or not np.isfinite(s) for s in stay.values())
    settle = float(np.median([np.inf if s is None else s for s in stay.values()]))
    cover = [mean(get(s, "coverage95")) for s in (CLEAN, WRONG_START)]
    volt = mean(get("open_loop", "voltage_rmse_mv", e="model"))
    own, cc = by_temperature(get(ERRORS)), by_temperature(get(ERRORS, e="coulomb_counting"))
    edge, cap = mean(get(CLEAN, group="edge")), mean(get("capacity_10_percent_too_high"))
    invalid = sum(r.get("invalid_steps", 0) for r in rows if r["estimator"] == est)
    out = {
        "L1": (mean(clean) <= 1.5 and max(temps.values()) <= 2.5, {"mean": mean(clean), "temperatures": temps}),
        "L2": (mean(wrong) <= 2.0 and max(wrong.values()) <= 4.0, {"mean": mean(wrong), "worst": max(wrong.values())}),
        "L3": (settle <= 600 and never == 0, {"median_s": settle, "never": never}),
        "L4": (min(cover) >= 0.9, {"clean": cover[0], "errors_wrong_start": cover[1]}),
        "L5": (volt <= 40, {"voltage_rmse_mv": volt}),
        "L6": (all(own[t] < cc[t] for t in own), {"filter": own, "coulomb_counting": cc}),
        "L7": (edge <= 2.5, {"mean": edge}),
        "L8": (cap <= 3.5, {"mean": cap}),
        "X1": (invalid == 0, {"invalid_steps": invalid}),
    }
    return {k: {"met": bool(ok), **v} for k, (ok, v) in out.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("result", type=Path)
    ap.add_argument("old_model", type=Path, nargs="?")
    ap.add_argument("--estimator", default=PRIMARY)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    rows = table(args.result)
    report: dict = {e: criteria(rows, e) for e in dict.fromkeys((args.estimator, "ekf", "ekf_adaptive_resistance"))}
    report["intervals_mean_rmse_pp"] = {
        f"{group} {s}": interval(pick(rows, s, args.estimator, group, "rmse_pp").values())
        for group in ("main", "edge")
        for s in (CLEAN, WRONG_START)
    }
    if args.estimator != PRIMARY:
        report["comparison"] = {
            f"{group} {s}": {
                e: {
                    k: round(float(np.mean(list(pick(rows, s, e, group, k).values()))), 3)
                    for k in ("rmse_pp", "coverage95", "interval_half_width_pp")
                }
                for e in (args.estimator, PRIMARY)
            }
            for group in ("main", "edge")
            for s in dict.fromkeys(r["scenario"] for r in rows if r["estimator"] == args.estimator)
        }
    if args.old_model:
        old = table(args.old_model)
        report["old_model_ekf"] = criteria(old, "ekf")
        new_clean, old_clean = (pick(r, CLEAN, "ekf", "main", "rmse_pp") for r in (rows, old))
        diff = {k: new_clean[k] - old_clean[k] for k in new_clean}
        report["H6"] = {
            "met": float(np.mean(list(diff.values()))) < 0,
            "mean_change_pp": float(np.mean(list(diff.values()))),
            "interval": interval(diff.values()),
            "better_in": f"{sum(v < 0 for v in diff.values())} of {len(diff)} cycles",
        }
    text = json.dumps(report, indent=1)
    if args.out:
        args.out.write_text(text + "\n", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
