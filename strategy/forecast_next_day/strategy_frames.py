"""StrategyFrameReader — the singleton strategy's own signal path, read
without the engine (strategy.forecast_next_day.strategy_frames).

THE FORECAST'S INPUT IS THE STRATEGY'S OWN FRAME (2026-12-14,
user-directed "refactor so that the signal is actual from strategy
singleton"). One component reads what the nightly run itself reads, per
code and per the kernel that code resolved:

  - the code's RESOLVED KERNEL — ``strategy.algo_configs`` for the
    nightly portfolio (``PortfolioRunner.resolve_kernel_groups``: codes
    sharing identical resolved params run as one group, exactly the
    grouping Phase 2 of a strategy run uses);
  - the collector's own mixed FETCH (``AlgoSignalCollector.
    fetch_signal_data``: the families' picked-up events, the SIGNAL
    NORMALIZATION, the continuous dims' rank curves) and APPLY
    (``apply_signals``: the kernel blend) — everything but the engine.

So a scenario is blended over the same ``sig_<family>`` columns, the
same day potentials and the same continuous tilts the run's own
backtest saw — no second reading of the rule cells. The frame is
trimmed to the analysis horizon the runner caps at, and the incremental
planner plays no part here: every code the caller names is read, whether
or not its live run is up to date (the forecast re-reads the signal
path, never the stored run).

Scope is the caller's argument (the run's codes / the CLI's ``--codes``);
the family selection is the nightly tier's own ``--algo`` list
(:class:`~strategy.forecast_next_day.strategy_link.NightlyPortfolio`).

cudf note (cudf-dtypes): no frame compute here — the collector's fetch
/ apply own it; this module batches codes and hands each code's blended
slice on.
"""
from __future__ import annotations

import logging
from typing import (Any, AsyncIterator, Dict, List, Mapping, Optional,
                    Sequence, Tuple)

import numpy as np
import pandas as pd

from strategy._common.constants import DEFAULT_BUY_NOTIONAL
from strategy._trading.constants import DEFAULT_FAULT_TOLERANCE
from strategy.factors_and_algos import AlgoSignalCollector
from strategy.factors_and_algos._kernel import KernelParams
from strategy.factors_and_algos.portfolio import PortfolioRunner, portfolio_name
from strategy.singleton_trading import STRATEGY_PARAMS

logger = logging.getLogger(__name__)

#: Codes per read batch — bounds the family frames + the unified blended
#: frame held at once (the strategy runner's own batch is 500; a forecast
#: pass also holds its rule-cell histories beside the frames).
READ_BATCH_CODES: int = 120


#: ``(params, kernel, codes)`` — codes whose resolved run params are
#: identical (``PortfolioRunner.resolve_kernel_groups``).
KernelGroup = Tuple[Dict[str, Any], KernelParams, List[str]]


class StrategyFrameBatch:
    """One read batch: each code's REAL blended frame (one code per
    frame, sorted by date) + what produced it — the group's resolved
    params and kernel, and the collector's reason builder (its own
    state is what the ``__MIX__`` evidence reads)."""

    __slots__ = ("sec_type", "codes", "params", "kernel", "frames",
                 "reason_fn", "families")

    def __init__(
        self,
        sec_type: str,
        codes: Sequence[str],
        params: Mapping[str, Any],
        kernel: KernelParams,
        frames: Mapping[str, pd.DataFrame],
        families: Sequence[str],
        reason_fn,
    ) -> None:
        self.sec_type = sec_type
        self.codes = list(codes)
        self.params = dict(params)
        self.kernel = kernel
        self.frames = dict(frames)
        self.families = list(families)
        self.reason_fn = reason_fn

    def frame_of(self, code: str) -> Optional[pd.DataFrame]:
        """The code's blended frame — None when the fetch carried no bar
        for it inside the horizon."""
        return self.frames.get(code)


class StrategyFrameReader:
    """Reads the nightly portfolio's blended signal frames for a scope,
    code-kernel group by code-kernel group, batch by batch."""

    def __init__(
        self,
        conn,
        *,
        selection: Mapping[str, float],
        fault_tolerance: float = DEFAULT_FAULT_TOLERANCE,
        buy_notional: float = DEFAULT_BUY_NOTIONAL,
        kernel_overrides: Optional[dict] = None,
    ) -> None:
        self._conn = conn
        self._selection = {name: float(w) for name, w in selection.items()}
        self._fault_tolerance = float(fault_tolerance)
        self._collector = AlgoSignalCollector(self._selection)
        # The engine's trading layer exactly as the run resolves it
        # (``strategy.singleton_trading.__main__``): the SELL holding gate
        # and the pinned fault tolerance ride the params the blend and
        # the reason builder read.
        trading_layer = {
            "min_holding_period": STRATEGY_PARAMS["min_holding_period"],
            "buy_notional": float(buy_notional),
        }
        if self._fault_tolerance > 0:
            trading_layer["fault_tolerance"] = self._fault_tolerance
        self._runner = PortfolioRunner(
            conn, pool=None, collector=self._collector,
            selection=self._selection, trading_layer=trading_layer,
            fault_tolerance=self._fault_tolerance,
            kernel_overrides=kernel_overrides,
            force=False, seq_no=None, t0=0.0,
        )

    @property
    def strategy_name(self) -> str:
        """The nightly mixed portfolio's strategy_name (the identity the
        forecast rows carry)."""
        return portfolio_name(self._selection,
                              fault_tolerance=self._fault_tolerance)

    @property
    def selection(self) -> List[str]:
        """The portfolio's families in the tier's ``--algo`` order."""
        return list(self._selection)

    async def kernel_groups(
        self, sec_type: str, codes: Sequence[str],
    ) -> List[KernelGroup]:
        """``(params, kernel, codes)`` per distinct resolved config over
        ``codes`` — the strategy run's own Phase-2 grouping (the runner's
        group record also flags a CLI/DB kernel override, which the
        forecast does not read)."""
        grouped = await self._runner.resolve_kernel_groups(
            sec_type=sec_type, codes=list(codes))
        return [(params, kernel, group_codes)
                for params, kernel, _has_override, group_codes in grouped]

    async def read(
        self, sec_type: str, group: KernelGroup, *, horizon,
    ) -> AsyncIterator[StrategyFrameBatch]:
        """The blended frame of each of the group's codes, batch by
        batch. ``horizon`` is the analysis horizon the strategy runner
        caps its bars at (None = no cap)."""
        params, kernel, codes = group
        # The fetch must know its kernel BEFORE it runs (the continuous
        # dims' curves + the signal normalization are the kernel's).
        self._collector.set_kernel_sources_cfg(kernel)
        for start in range(0, len(codes), READ_BATCH_CODES):
            batch = codes[start:start + READ_BATCH_CODES]
            df = await self._collector.fetch_signal_data(
                self._conn, sec_type, batch)
            if df is None or df.empty:
                logger.info("[forecast-frames] %s: no signal rows for a "
                            "batch of %d code(s) — skipped", sec_type,
                            len(batch))
                continue
            if horizon is not None:
                # The runner's own cap: the backtest never runs past the
                # dates the analysis build covers.
                df = df[df["date"] <= np.datetime64(horizon, "us")]
                if df.empty:
                    continue
            df = self._collector.apply_signals(df, params)
            frames: Dict[str, pd.DataFrame] = {
                str(code): part
                for code, part in df.groupby("code", sort=False)
            }
            # The gate families the blend read (selection order): the
            # ones whose signal column reached the unified frame.
            families = [
                name for name in self._selection
                if f"algo_conf_{name}" in df.columns
            ]
            yield StrategyFrameBatch(
                sec_type, batch, params, kernel, frames, families,
                self._collector.build_signal_reason,
            )


__all__ = ["KernelGroup", "READ_BATCH_CODES", "StrategyFrameBatch",
           "StrategyFrameReader"]
