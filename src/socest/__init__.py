"""socest: Li-ion state-of-charge estimation with identified 2RC models."""
from .cell import CellParams, simulate
from .estimators import EKF, UKF, Tuning, coulomb_counting, run
from .identify import identify_hppc
from .profiles import drive_cycle_current, hppc_profile
from .sensors import SensorErrors, measure

__all__ = [
           "EKF",
           "UKF",
           "CellParams",
           "SensorErrors",
           "Tuning",
           "coulomb_counting",
           "drive_cycle_current",
           "hppc_profile",
           "identify_hppc",
           "measure",
           "run",
           "simulate",
]
__version__ = "0.1.0"
