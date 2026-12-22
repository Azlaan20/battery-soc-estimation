"""2RC model whose parameters depend on SOC and cell temperature."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from .cell import CellParams

TABLES = ("r0", "r1", "tau1", "r2", "tau2")


@dataclass
class ThermalModel:
    """One identified parameter set per chamber temperature, all on the same SOC grid.

    Between temperatures, the logarithm of each parameter is interpolated linearly. Outside the identified range the
    nearest set is used. The OCV curve is the same at all temperatures.
    """

    temperatures: np.ndarray  # [degC], ascending; measured cell temperature of each identification test
    sets: list[CellParams]
    resolution: float = 0.25  # [K] sets are cached on this grid
    _cache: dict[int, CellParams] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.temperatures = np.asarray(self.temperatures, float)
        if len(self.sets) != len(self.temperatures) or np.any(np.diff(self.temperatures) <= 0):
            raise ValueError("one parameter set per temperature is needed, in ascending order")
        if any(not np.array_equal(s.soc_grid, self.sets[0].soc_grid) for s in self.sets):
            raise ValueError("all parameter sets need the same SOC grid")

    def at(self, temperature: float) -> CellParams:
        t = self.temperatures
        key = round(float(np.clip(temperature, t[0], t[-1])) / self.resolution)
        if key not in self._cache:
            x = float(np.clip(key * self.resolution, t[0], t[-1]))
            i = int(np.clip(np.searchsorted(t, x) - 1, 0, max(len(t) - 2, 0)))
            j = min(i + 1, len(t) - 1)
            w = 0.0 if i == j else (x - t[i]) / (t[j] - t[i])
            a, b = self.sets[i], self.sets[j]
            tab = {n: np.exp((1 - w) * np.log(getattr(a, n)) + w * np.log(getattr(b, n))) for n in TABLES}
            i0 = a.i0 if a.i0 == b.i0 else a.i0 ** (1 - w) * b.i0**w
            self._cache[key] = CellParams(
                capacity_ah=a.capacity_ah, soc_grid=a.soc_grid, ocv_soc=a.ocv_soc, ocv_v=a.ocv_v, i0=i0, **tab
            )
        return self._cache[key]

    def to_dict(self) -> dict:
        s = self.sets[0]
        load = {} if all(np.isinf(p.i0) for p in self.sets) else {"i0": [p.i0 for p in self.sets]}
        return load | {
            "capacity_ah": s.capacity_ah,
            "ocv_soc": s.ocv_soc.tolist(),
            "ocv_v": s.ocv_v.tolist(),
            "soc_grid": s.soc_grid.tolist(),
            "temperatures": self.temperatures.tolist(),
            "tables": [{n: getattr(p, n).tolist() for n in TABLES} for p in self.sets],
        }

    @classmethod
    def from_dict(cls, d: dict) -> ThermalModel:
        common: dict[str, Any] = {k: np.array(d[k], float) for k in ("ocv_soc", "ocv_v", "soc_grid")}
        common["capacity_ah"] = float(d["capacity_ah"])
        sets = [
            replace(CellParams(**common), **{n: np.array(t[n], float) for n in TABLES}, i0=i0)  # type: ignore[arg-type]
            for t, i0 in zip(d["tables"], d.get("i0", [float("inf")] * len(d["tables"])))
        ]
        return cls(np.array(d["temperatures"], float), sets)
