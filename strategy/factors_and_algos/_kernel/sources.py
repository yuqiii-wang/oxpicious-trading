"""Kernel sources — WHICH valuation / risk curve the today kernels read.

Schema + resolution only — no pandas, no DB (the fetch is
:mod:`strategy.factors_and_algos._kernel.fetch`, the scoring is
:mod:`strategy.factors_and_algos._kernel.pipeline`).

The valuation and risk kernels read one curve each off the Signals
Valuation / Risks pages' substrates — ``analysis_signals.valuation`` and
``analysis_signals.risk`` — and score it by its OWN-HISTORY TRAILING
PERCENTILE RANK (``pct_rank``), the pages' default read:

  - valuation: the rank mapped to CHEAPNESS [-1, 1] (+1 = cheapest in
    its own trailing history). Which end is cheap depends on the curve:
    a PE / PE ratio reads HIGH = expensive, a yield spread or a premium
    reads HIGH = cheap (:data:`HIGH_IS_CHEAP`);
  - risk: the rank mapped to RISK [-1, 1] (+1 = the curve's risk end —
    the rule registry's own ``high`` side: the roof-pressed, stretched
    reading).

A kernel names its curve by its static.label_dim codes; an unset code
resolves to the scope's default — the raw PE on every equity scope, the
policy-rate spread on debt; the trailing-year roof/floor range position
for risk. A scope the curve does not publish for (risk on debt) simply
reads neutral.
"""
from __future__ import annotations

from typing import Dict

from pydantic import BaseModel

from _common.labels import (
    RISK_SUB_TYPE_CODE,
    RISK_TYPE_CODE,
    VALUATION_TYPE_CODE,
)
from strategy.factors_and_algos._kernel.config import KernelParams

#: The valuation types whose HIGH end is the CHEAP end (a wide spread /
#: a fat premium = the security cheap): everything but the PE and the
#: PE ratio, whose high end is expensive.
HIGH_IS_CHEAP = frozenset(
    VALUATION_TYPE_CODE[name]
    for name in ("spread_treasury", "spread_policy",
                 "equity_bond_premium", "bond_equity_premium")
)

#: The default valuation curve: the raw PE (``valuation_type`` 0) — the
#: one curve every equity scope publishes daily.
DEFAULT_VALUATION_TYPE: int = VALUATION_TYPE_CODE["pe"]

#: The default valuation curve where the PE does not exist: the debt
#: scopes read the yield's spread to the OMO policy rate (HIGH = the
#: yield stretched vs policy = the bond cheap) — the spread every debt
#: series carries.
_DEFAULT_VALUATION_TYPE_BY_SEC_TYPE: Dict[str, int] = {
    "debt": VALUATION_TYPE_CODE["spread_policy"],
}

#: The default risk curve: the roof/floor family's trailing-year range
#: position (``risk_type`` roof_floor_gap × ``risk_sub_type``
#: range_position_252d) — where the close sits inside its 252-session
#: roof/floor close range, ranked against its own history (HIGH = the
#: roof-pressed, stretched reading).
DEFAULT_RISK_TYPE: int = RISK_TYPE_CODE["roof_floor_gap"]
DEFAULT_RISK_SUB_TYPE: int = RISK_SUB_TYPE_CODE["range_position_252d"]


class KernelSources(BaseModel):
    """The two curves a study's fetched frame carries — resolved for one
    scope. Set by the fetch (:mod:`..._kernel.fetch`), read by the blend:
    a kernel whose configured curve is NOT the fetched one reads neutral
    (never scores a different curve under the wrong cheapness sign)."""

    sec_type: str
    valuation_type: int
    risk_type: int
    risk_sub_type: int

    model_config = {"extra": "forbid", "frozen": True}

    @classmethod
    def resolve(cls, cfg: KernelParams, sec_type: str) -> "KernelSources":
        """The curves ``cfg`` names on ``sec_type``: an unset code takes
        the scope's default."""
        valuation_type = cfg.valuation.valuation_type
        risk_type = cfg.risk.risk_type
        risk_sub_type = cfg.risk.risk_sub_type
        return cls(
            sec_type=sec_type,
            valuation_type=(
                valuation_type if valuation_type is not None
                else _DEFAULT_VALUATION_TYPE_BY_SEC_TYPE.get(
                    sec_type, DEFAULT_VALUATION_TYPE)
            ),
            risk_type=(risk_type if risk_type is not None
                       else DEFAULT_RISK_TYPE),
            risk_sub_type=(risk_sub_type if risk_sub_type is not None
                           else DEFAULT_RISK_SUB_TYPE),
        )

    # ------------------------------------------------------------------
    def valuation_is(self, cfg: KernelParams, sec_type: str) -> bool:
        """True when this frame's valuation curve is the one ``cfg``
        names for the scope — else the valuation kernel reads neutral."""
        wanted = self.resolve(cfg, sec_type)
        return (self.sec_type == sec_type
                and self.valuation_type == wanted.valuation_type)

    def risk_is(self, cfg: KernelParams, sec_type: str) -> bool:
        """True when this frame's risk curve is the one ``cfg`` names for
        the scope — else the risk kernel reads neutral."""
        wanted = self.resolve(cfg, sec_type)
        return (self.sec_type == sec_type
                and self.risk_type == wanted.risk_type
                and self.risk_sub_type == wanted.risk_sub_type)

    @staticmethod
    def high_is_cheap(valuation_type: int) -> bool:
        """The curve's cheap end sits at its HIGH rank."""
        return valuation_type in HIGH_IS_CHEAP


__all__ = [
    "DEFAULT_RISK_SUB_TYPE",
    "DEFAULT_RISK_TYPE",
    "DEFAULT_VALUATION_TYPE",
    "HIGH_IS_CHEAP",
    "KernelSources",
]
