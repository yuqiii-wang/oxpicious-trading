"""NightlyPortfolio — the nightly mixed portfolio's identity
(strategy.forecast_next_day.strategy_link).

The forecast decides under the NIGHTLY PORTFOLIO: the singleton strategy
run that ``strategy_daily``'s non-oracle ``strategy.singleton_trading``
step drives per sec_type. Its CLI args live in
scripts/orchestration/strategy_daily.json — the single source of the
family list; this class reads them (no duplicated config) and derives
the portfolio's family selection and strategy_name.

The reverse link is GONE (2026-12-14, the strategy's-own-signal
refactor). The forecast used to SPAWN a strategy run when the nightly
portfolio was behind the bar horizon — it read the run's stored
position state. It now runs the strategy's own signal path itself (the
kernel blend and the engine's book are recomputed per scenario), so it
never needs a stored run to be fresh, and the CLI's ``--skip-strategy``
flag went with the spawn.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from strategy._trading.constants import DEFAULT_FAULT_TOLERANCE
from strategy.forecast_next_day import NIGHTLY_TIER_JSON
from strategy.factors_and_algos.portfolio import portfolio_name

logger = logging.getLogger(__name__)


class NightlyPortfolio:
    """The nightly portfolio's identity: its CLI args (from the tier
    JSON), its family selection and its strategy_name."""

    def __init__(self, repo_root: Path) -> None:
        self._tier_path = repo_root / NIGHTLY_TIER_JSON

    def nightly_args(self, sec_type: str = "index") -> list:
        """The strategy_daily tier's non-oracle ``strategy.singleton_trading``
        CLI args for ``sec_type`` verbatim — the forecast reuses the
        canonical family list / scope; a malformed or missing tier file
        raises (the link is a hard contract, not a best effort)."""
        raw = json.loads(self._tier_path.read_text(encoding="utf-8"))
        for key in sorted(raw, key=lambda k: int(k) if k.isdigit() else 9999):
            step = raw[key]
            if step.get("script") != "strategy.singleton_trading":
                continue
            args = list(step.get("args", []))
            st = (
                args[args.index("--sec-type") + 1]
                if "--sec-type" in args else "index"
            )
            algo = (
                args[args.index("--algo") + 1]
                if "--algo" in args else ""
            )
            if st == sec_type and algo.strip() != "oracle":
                return args
        raise ValueError(
            f"{NIGHTLY_TIER_JSON} has no non-oracle strategy.singleton_trading "
            f"step for sec_type={sec_type!r} — update the forecast link",
        )

    def has_nightly_step(self, sec_type: str) -> bool:
        """True when the tier carries a non-oracle ``strategy.singleton_trading``
        step for ``sec_type`` — the non-raising probe behind the entry
        points' operator-error guards (the forecast is only runnable for
        a sec_type the nightly tier runs a mixed portfolio for)."""
        try:
            self.nightly_args(sec_type)
        except ValueError:
            return False
        return True

    def selection(self, sec_type: str = "index") -> dict:
        """The portfolio's families as a selection ``{family: 1.0}`` in the
        tier's ``--algo`` order (the collector's own shape — weighting is
        the kernel's, never the selection's)."""
        args = self.nightly_args(sec_type)
        algo = args[args.index("--algo") + 1]
        return {name.strip(): 1.0 for name in algo.split(",") if name.strip()}

    def strategy_name(self, sec_type: str = "index") -> str:
        """The nightly mixed portfolio's strategy_name for ``sec_type``
        (portfolio_name over the tier's --algo list at the pinned default
        fault tolerance — the same construction the nightly run writes)."""
        return portfolio_name(
            self.selection(sec_type), fault_tolerance=DEFAULT_FAULT_TOLERANCE)


__all__ = ["NightlyPortfolio"]
