"""The oracle model config's CLOSED search space — the exhaustive grid.

WHY EXHAUSTIVE, AND WHY THAT IS THE WHOLE OPTIMIZER: the oracle's
signals and each pivot's grade are static — fixed by the analysis tier
and known a priori — so a model config's whole effect on the replay is
its confidence mapping, a closed space over a few knobs. Nothing has to
be LEARNT: every point can simply be replayed, once, and the best one
read off. There is no staged search, no sweep order, no seed, no
budget — the kernel trainer's apparatus exists for a landscape of
interacting family weights and has no counterpart here.

THE SPACE (2026-12-15, with the compounding account — the module
docstring of ``_oracle/config.py``), 197 points:

    the DEFAULT first (trial 0)   the model an untrained oracle runs —
                                   the compounding account at its
                                   production settings; the point every
                                   candidate must beat
    the account's variants (3)     ``sizing="wealth"`` over
                                   ``entry`` {first, lowest} x
                                   ``swings`` {all, positive}, minus the
                                   default — is waiting for a run's
                                   lowest pivot worth it, is sitting out
                                   the net-negative swings worth it
    positive fixed lots (1)        ``sizing="units"`` + ``swings=
                                   "positive"`` — the fixed-lot PNL
                                   optimum, the account's reference cell
    the grade curve (192)          ``sizing="units"`` + ``swings="all"``
                                   — the replay until 2026-12-15, its
                                   LEGACY IDENTITY first (the raw grade
                                   as fixed lots), then
                                   ``grade_power`` 0.25 / 0.5 / 0.75 /
                                   1 / 1.5 / 2 / 3 / 4 x ``grade_floor``
                                   0 / 20 / 40 / 60 / 80 / 100 x
                                   ``null_conf`` 50 / 100 x ``exit_mode``
                                   swing / full

The per-side overrides (``buy_power`` / ``sell_power`` / ``buy_floor`` /
``sell_floor``) stay LOADABLE in a stored row but are not searched:
they multiply the curve for a refinement the shared knobs have not
asked for.
"""
from __future__ import annotations

from itertools import product
from typing import Dict, List, Tuple

from strategy.factors_and_algos._oracle.config import (
    ENTRY_FIRST,
    ENTRY_LOWEST,
    SIZING_UNITS,
    SIZING_WEALTH,
    SWINGS_ALL,
    SWINGS_POSITIVE,
    OracleModelConfig,
)

__all__ = ["OracleSpace"]


class OracleSpace:
    """Every model config the oracle's trainer replays — a fixed, ordered
    list. Stateless; the vocabulary is class data."""

    #: The account's two decisions.
    ENTRIES: Tuple[str, ...] = (ENTRY_FIRST, ENTRY_LOWEST)
    SWINGS: Tuple[str, ...] = (SWINGS_ALL, SWINGS_POSITIVE)
    #: The grade curve's axes (the ``sizing="units"`` + ``swings="all"``
    #: model — the fixed-lot replay).
    GRADE_POWERS: Tuple[float, ...] = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)
    GRADE_FLOORS: Tuple[float, ...] = (0.0, 20.0, 40.0, 60.0, 80.0, 100.0)
    NULL_CONFS: Tuple[float, ...] = (50.0, 100.0)
    EXIT_MODES: Tuple[str, ...] = ("swing", "full")

    def axes(self) -> Dict[str, Tuple]:
        """The grid's axes in construction order — the run log's and the
        ledger header's face."""
        return {
            "sizing": (SIZING_WEALTH, SIZING_UNITS),
            "entry": self.ENTRIES,
            "swings": self.SWINGS,
            "grade_power": self.GRADE_POWERS,
            "grade_floor": self.GRADE_FLOORS,
            "null_conf": self.NULL_CONFS,
            "exit_mode": self.EXIT_MODES,
        }

    def size(self) -> int:
        """The grid's size — the default plus every other point."""
        account = len(self.ENTRIES) * len(self.SWINGS)
        curve = (len(self.GRADE_POWERS) * len(self.GRADE_FLOORS)
                 * len(self.NULL_CONFS) * len(self.EXIT_MODES))
        return account + 1 + curve

    def points(self) -> List[OracleModelConfig]:
        """Every model of the space in a DETERMINISTIC order — the
        production default first (trial 0), then the account's variants,
        the positive fixed lots and the grade curve (its legacy identity
        first)."""
        default = OracleModelConfig()
        account = [
            OracleModelConfig(sizing=SIZING_WEALTH, entry=entry, swings=swings)
            for entry, swings in product(self.ENTRIES, self.SWINGS)
        ]  # the default IS one of them — move it to the front
        account.remove(default)
        positive_lots = [
            OracleModelConfig(sizing=SIZING_UNITS, swings=SWINGS_POSITIVE)]
        curve = [
            OracleModelConfig(sizing=SIZING_UNITS, swings=SWINGS_ALL, scale={
                "grade_power": power,
                "grade_floor": floor,
                "null_conf": null,
                "exit_mode": mode,
            })
            for power, floor, null, mode in product(
                self.GRADE_POWERS, self.GRADE_FLOORS,
                self.NULL_CONFS, self.EXIT_MODES,
            )
        ]
        legacy_identity = OracleModelConfig(
            sizing=SIZING_UNITS, swings=SWINGS_ALL)
        curve.remove(legacy_identity)
        return [default, *account, *positive_lots, legacy_identity, *curve]
