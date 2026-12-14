"""Current-value source fetchers of the live breach check
(live.live_signals.analysis.fetch._sources).

Everything here is DATA ACCESS, not signal logic — the latest value of
each source kind for ONE code, each queried at most once per check and
bounded as-of. ValueSources.fetch_current_values routes by the
value-source map (_values): only the sources the active signal types
actually consume are queried.

AS-OF MODE: every ``as_of`` parameter bounds the fetch to the latest
row AT OR BEFORE D — the value sources are daily tables, so the
as-of evaluation replays "what the live check would have seen on D".

The bollinger family's current σ-depth z is computed ON THE FLY from
the code's last closes (2026-10-10 — the analysis.mov_ave_boll
value-source table is gone; the family's signal values are in-engine
everywhere now). The daily z of the latest close per window is the
classic trailing construction the analysis_signals engine writes —
population σ, min_periods=W, degenerate σ skipped (never invented).

The money-flow families (vwap / mfi, 2026-12-08) read the STORED
day-close columns of analysis.mov_ave_money_flow (the rsi pattern —
the latest built row is the live value; it lands with the ma-spread
build, so the check evaluates the last built day) and the mfi ADAPTIVE
tail bars ride the same trailing-quantile construction over the stored
mfi series (the fetch_rsi_tail_bars view is generic over table +
columns — one render per family).
"""
from __future__ import annotations

import datetime
import statistics

from asyncpg import Connection

from _common.labels import SEC_TYPE_CODE
from _common.sql_views import frag, render_sql_view
from analysis.mov_ave_spread.config.price_sources import PRICE_SOURCE
from analysis.mov_ave_spread.steps.rsi import RSI_WINDOWS
from analysis.analysis_signals.config import (
    BOLL_WINDOWS,
    MFI_BAR_MIN_PERIODS,
    MFI_BAR_WINDOW_DAYS,
    MFI_ENTRY_WINDOWS,
    RSI_BAR_MIN_PERIODS,
    RSI_BAR_WINDOW_DAYS,
)

from live.live_signals.config import MF_TABLE, RSI_TABLE
from live.live_signals.analysis.fetch._values import (
    _BOLL_ROW_KINDS,
    _MF_ROW_KINDS,
    _RSI_ROW_KINDS,
    SIGNAL_VALUE_SOURCE,
    LiveValues,
)

# degenerate-σ guard of the on-the-fly boll z (the retired
# analysis_signals.BOLL_SIGMA_FLOOR constant went with the old boll
# value-source table; the engine's own compute guards the same case —
# a zero-σ window has no depth to measure)
BOLL_SIGMA_FLOOR = 1e-12


def _linear_quantile(sorted_vals: list[float], q: float) -> float:
    """Linear-interpolated quantile over a pre-sorted list — pandas'
    default (the engine's grouped_rolling_quantile semantics)."""
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


class ValueSources:
    """Current-value sources of one check (conn-scoped store).

    Constructed once per check connection: ``ValueSources(conn)`` — the
    former conn-first module functions are methods with the same names,
    SQL and sequencing (``conn`` became ``self._conn``); only the pure
    ``_linear_quantile`` helper stays module-level."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    async def _fetch_latest_indicators(
        self, sec_type: str, code: str,
        as_of: datetime.date | None = None,
    ) -> dict[int, float]:
        """The latest rsi_{W} (analysis.mov_ave_rsi), keyed by window.
        The stored column is rsi_{W}days — aliased to the bare window key.
        ``as_of`` bounds to the latest row at-or-before D."""
        cols = ", ".join(f"rsi_{w}days::float8 AS rsi_{w}" for w in RSI_WINDOWS)
        # live/live_signals/analysis/fetch/_sources/fetch_latest_indicators
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_sources/fetch_latest_indicators",
            rsi_columns=frag(cols),
            rsi_table=frag(RSI_TABLE),
            # analysis.mov_ave_rsi.sec_type stores its static.label_dim
            # SMALLINT code (the label-code contract) — the run's sec_type
            # label maps once here.
            sec_type=SEC_TYPE_CODE[sec_type], code=code, as_of=as_of,
        )
        row = await self._conn.fetchrow(view.sql, *view.params)
        if row is None:
            return {}
        return {w: row[f"rsi_{w}"] for w in RSI_WINDOWS
                if row[f"rsi_{w}"] is not None}

    async def _fetch_latest_boll(
        self, sec_type: str, code: str,
        as_of: datetime.date | None = None,
    ) -> dict[int, float]:
        """The code's current Bollinger σ-depth z per window, computed from
        its last closes (the mov_ave_spread price convention — ETF adjusted
        close): the LATEST close's depth z = (close − SMA_W) / σ_W, the
        population σ over the trailing W closes, min_periods=W (fewer rows
        → no value) and degenerate σ skipped. ``as_of`` bounds the price
        history to rows at-or-before D (the value the daily z had then)."""
        base, price_expr = PRICE_SOURCE[sec_type]
        # live/live_signals/analysis/fetch/_sources/fetch_latest_boll
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_sources/fetch_latest_boll",
            price_expr=frag(price_expr),
            price_base=frag(base),
            code=code, as_of=as_of,
            boll_max_window=frag(str(max(BOLL_WINDOWS))),
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        if not rows:
            return {}
        # ascending: oldest .. latest (the latest close is the depth anchor)
        prices = [r["price"] for r in rows][::-1]
        out: dict[int, float] = {}
        for w in BOLL_WINDOWS:
            if len(prices) < w:
                continue
            window = prices[-w:]
            sigma = statistics.pstdev(window)
            if sigma is None or sigma <= BOLL_SIGMA_FLOOR:
                continue
            out[w] = (prices[-1] - statistics.fmean(window)) / sigma
        return out

    async def fetch_rsi_tail_bars(
        self, sec_type: str, code: str,
        windows: set[int], pcts: set[int],
        as_of: datetime.date | None = None,
    ) -> dict[tuple[int, int, str], float]:
        """The mov_rsi per-code ADAPTIVE bars for this check, keyed
        (window, tail_pct, 'buy' | 'sell'): for each (window, pct, side)
        the trailing RSI_BAR_WINDOW_DAYS (2520) quantile SHIFTED one row —
        fetched as the newest 2551 daily rsi rows at-or-before ``as_of``,
        DROPPING the newest (the current value's anchor row, mirroring the
        engine's shift so the bar never includes the day it gates), then
        the linear-interpolated quantile over the rest (min_periods=252;
        thinner windows carry no bar — never invented)."""
        if not windows or not pcts:
            return {}
        cols = ", ".join(f"rsi_{w}days::float8" for w in sorted(windows))
        # live/live_signals/analysis/fetch/_sources/fetch_rsi_tail_bars
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_sources/fetch_rsi_tail_bars",
            rsi_columns=frag(cols),
            rsi_table=frag(RSI_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type], code=code, as_of=as_of,
            rsi_bar_window_limit=frag(str(RSI_BAR_WINDOW_DAYS + 1)),
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        if len(rows) < RSI_BAR_MIN_PERIODS + 1:
            return {}
        # rows are DESC (newest first): drop the NEWEST (the current value's
        # anchor row, mirroring the engine's shift so the bar never includes
        # the day it gates), then ascending oldest .. newest
        bar_rows = list(reversed(rows[1:]))
        out: dict[tuple[int, int, str], float] = {}
        for w in sorted(windows):
            vals = sorted(
                r[f"rsi_{w}days"] for r in bar_rows
                if r[f"rsi_{w}days"] is not None
            )
            if len(vals) < RSI_BAR_MIN_PERIODS:
                continue
            for pct in sorted(pcts):
                q = pct / 100.0
                out[(w, pct, "buy")] = _linear_quantile(vals, q)
                out[(w, pct, "sell")] = _linear_quantile(vals, 1.0 - q)
        return out

    async def _fetch_latest_money_flow(
        self, sec_type: str, code: str,
        as_of: datetime.date | None = None,
    ) -> dict[str, float]:
        """The latest money-flow row's day-close columns the mf cells
        read (analysis.mov_ave_money_flow — the vwap stretch's σ-depth
        z and the mfi tail windows' MFI), keyed by column name.
        ``as_of`` bounds to the latest row at-or-before D. The rsi
        fetch view is generic over table + aliased columns — one
        render here."""
        cols = ", ".join(
            ["vwap_20_dev::float8 AS vwap_20_dev"]
            + [f"mfi_{w}::float8 AS mfi_{w}" for w in MFI_ENTRY_WINDOWS]
        )
        # live/live_signals/analysis/fetch/_sources/fetch_latest_indicators
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_sources/"
            "fetch_latest_indicators",
            rsi_columns=frag(cols),
            rsi_table=frag(MF_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type], code=code, as_of=as_of,
        )
        row = await self._conn.fetchrow(view.sql, *view.params)
        if row is None:
            return {}
        keys = ["vwap_20_dev"] + [f"mfi_{w}" for w in MFI_ENTRY_WINDOWS]
        return {k: row[k] for k in keys if row[k] is not None}

    async def fetch_mfi_tail_bars(
        self, sec_type: str, code: str,
        windows: set[int], pcts: set[int],
        as_of: datetime.date | None = None,
    ) -> dict[tuple[int, int, str], float]:
        """The mfi tail cells' per-code ADAPTIVE bars, keyed
        (window, tail_pct, 'buy' | 'sell') — the fetch_rsi_tail_bars
        construction verbatim over the STORED mfi series
        (analysis.mov_ave_money_flow): the newest
        MFI_BAR_WINDOW_DAYS + 1 daily rows at-or-before ``as_of``, the
        newest dropped (the engine's shift so the bar never includes
        the day it gates), the linear-interpolated quantile over the
        rest (min_periods=MFI_BAR_MIN_PERIODS; thinner windows carry
        no bar — never invented)."""
        if not windows or not pcts:
            return {}
        cols = ", ".join(f"mfi_{w}::float8" for w in sorted(windows))
        # live/live_signals/analysis/fetch/_sources/fetch_rsi_tail_bars
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_sources/"
            "fetch_rsi_tail_bars",
            rsi_columns=frag(cols),
            rsi_table=frag(MF_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type], code=code, as_of=as_of,
            rsi_bar_window_limit=frag(str(MFI_BAR_WINDOW_DAYS + 1)),
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        if len(rows) < MFI_BAR_MIN_PERIODS + 1:
            return {}
        # rows are DESC (newest first): drop the NEWEST (the current
        # value's anchor row), then ascending oldest .. newest
        bar_rows = list(reversed(rows[1:]))
        out: dict[tuple[int, int, str], float] = {}
        for w in sorted(windows):
            vals = sorted(
                r[f"mfi_{w}"] for r in bar_rows
                if r[f"mfi_{w}"] is not None
            )
            if len(vals) < MFI_BAR_MIN_PERIODS:
                continue
            for pct in sorted(pcts):
                q = pct / 100.0
                out[(w, pct, "buy")] = _linear_quantile(vals, q)
                out[(w, pct, "sell")] = _linear_quantile(vals, 1.0 - q)
        return out

    async def fetch_current_values(
        self,
        sec_type: str,
        code: str,
        signal_types: set[str],
        as_of: datetime.date | None = None,
        rsi_bar_windows: set[int] | None = None,
        rsi_bar_pcts: set[int] | None = None,
        mf_bar_windows: set[int] | None = None,
        mf_bar_pcts: set[int] | None = None,
    ) -> LiveValues:
        """The code's current values for the given active signal types —
        each source queried at most once (the source kinds derived from
        THE value-source map; only what the active types consume is
        queried). ``as_of`` bounds every source to its latest row at-or-
        before D (the on-demand replay basis). When the active mov_rsi /
        mfi tail cells need their ADAPTIVE bars, pass the (window, pct)
        sets — the trailing-quantile bars ride the same LiveValues
        (fetch once, shared by every cell)."""
        kinds = {SIGNAL_VALUE_SOURCE[t] for t in signal_types
                 if t in SIGNAL_VALUE_SOURCE}
        values = LiveValues()
        if kinds & _RSI_ROW_KINDS:
            values.rsi = await self._fetch_latest_indicators(
                sec_type, code, as_of,
            )
            if rsi_bar_windows and rsi_bar_pcts:
                values.rsi_bars = await self.fetch_rsi_tail_bars(
                    sec_type, code, rsi_bar_windows, rsi_bar_pcts,
                    as_of,
                )
        if kinds & _BOLL_ROW_KINDS:
            values.boll = await self._fetch_latest_boll(
                sec_type, code, as_of,
            )
        if kinds & _MF_ROW_KINDS:
            values.mf = await self._fetch_latest_money_flow(
                sec_type, code, as_of,
            )
            if mf_bar_windows and mf_bar_pcts:
                values.mf_bars = await self.fetch_mfi_tail_bars(
                    sec_type, code, mf_bar_windows, mf_bar_pcts,
                    as_of,
                )
        return values
