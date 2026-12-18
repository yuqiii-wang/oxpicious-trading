"""ForecastFetch — the forecast module's reads
(strategy.forecast_next_day.fetch).

One conn-scoped class, one method per sql_views read (the views live
under ``database/sql_views/strategy/forecast_next_day/`` — the module
owns ALL its reads; no other tier's view is imported). Everything
returns plain python structures (per-code dated scalar lists — the
sanctioned per-group host boundary), with the label decoding + jsonb
parsing the live tier does at its fetch boundary mirrored for the
active cells.

A ``DatedColumns`` history is ``(dates, {column: values})`` — the two
lists positionally aligned, oldest-first, ending at the analysis
tables' latest row; the evaluation resolves every position BY DATE.

The position state and the strategy horizon reads are GONE (2026-12-14,
the strategy's-own-signal refactor): the engine's book is replayed off
the strategy's own blended frame (``decision.EngineBook``), and the
forecast no longer spawns a strategy run.
"""
from __future__ import annotations

import json
from datetime import date
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from asyncpg import Connection

from _common.labels import (
    ACTION_CODE,
    ACTION_LABEL,
    SEC_TYPE_CODE,
    SIGNAL_SUB_TYPE_LABEL,
    SIGNAL_TYPE_CODE,
    SIGNAL_TYPE_LABEL,
)
from _common.sql_views import frag, render_sql_view
from _common.sql_writes import render_sql_write

from analysis.analysis_signals import config as sig_cfg
from analysis.mov_ave_spread.config.price_sources import (
    AMT_SOURCE,
    OHL_EST_FILTER,
    PRICE_SOURCE,
)

from strategy.forecast_next_day import CLOSE_ROW_LIMIT, SCENARIO_FAMILIES

# the analysis tier's value-source tables (the fetch vocabulary
# constants — analysis_signals' own _shared names, restated so the
# module's reads stay self-contained)
SIGNALS_TABLE = "analysis_signals.signal_rules"
SIGNAL_PERFORMANCE_TABLE = "analysis_signals.history_signal_performance"
SIGNAL_EVENTS_TABLE = "analysis_signals.history_signals"
TREND_DAYS_TABLE = "analysis.trend_days"
RSI_TABLE = "analysis.mov_ave_rsi"
MOMENTUM_TABLE = "analysis.mov_ave_momentum"
VOL_TABLE = "analysis.volatility"
MF_TABLE = "analysis.mov_ave_money_flow"

#: ``(dates, {column: values})`` — one code's dated analysis history.
DatedColumns = Tuple[List[date], Dict[str, List]]

# the momentum FIXED anchors the scenario space evaluates (columns keyed
# by the axis label; the vol-adaptive axes are not close-derivable)
_MOMENTUM_ANCHOR_AXES = ("5days", "20days")

# the EMA fetch cap — the macd signal line's EMA9 recursion fully
# converges over this window (decay 0.8^n ≈ 0 long before the cap; the
# engine's own recursion runs the full history, identical from here on)
_EMA_ROW_LIMIT = 500

# the bar-window fetch caps (the engine's whole bar window + the
# margin the recent-day K-absorb reads back through)
_RSI_ROW_LIMIT = sig_cfg.RSI_BAR_WINDOW_DAYS + 1
_MOMENTUM_ROW_LIMIT = sig_cfg.MOMENTUM_BAR_WINDOW_DAYS + 1
_VOL_ROW_LIMIT = sig_cfg.VOL_BAR_WINDOW_DAYS + 1
_MF_ROW_LIMIT = sig_cfg.MFI_BAR_WINDOW_DAYS + 1

# the money-flow INPUT ladder's calendar-row cap — the synthetic-day
# recompute needs the trailing 19 (vwap W=20) / 14 (mfi) VALID rows
# (turnover > 0), and valid rows are sparse on no-turnover stretches
# (~10% of ETF rows); 120 calendar rows yield ≥ 20 valid with margin
_MF_INPUT_ROW_LIMIT = 120

# how far back the trend-aware K-absorb's trend readings reach: the
# earliest anchor of a run minus a month covers the five traded rows
# before it across any closure
_TREND_LOOKBACK_DAYS = 31


def _tech_stats_table(sec_type: str) -> str:
    """The macd family's EMA source table per sec_type (one table per
    sec_type — no sec_type column on it)."""
    return f"stats.{sec_type}_tech_stats"


class ExistingForecast(NamedTuple):
    """A code's latest registered forecast: its anchor, and the model
    config its decision rows were made under (the JSONB text; None on
    rows written before the strategy's-own-signal refactor)."""

    anchor_date: date
    model_config: Optional[str]


def _dated(rows, columns: Sequence[str]) -> Dict[str, DatedColumns]:
    """Group ``code, date, <columns>`` rows (ordered by code, date) into
    one :data:`DatedColumns` history per code."""
    out: Dict[str, DatedColumns] = {}
    for r in rows:
        entry = out.get(r["code"])
        if entry is None:
            entry = ([], {name: [] for name in columns})
            out[r["code"]] = entry
        entry[0].append(r["date"])
        for name in columns:
            entry[1][name].append(r[name])
    return out


class ForecastFetch:
    """The forecast's conn-scoped read store — one method per view."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    # -- the price ladder -------------------------------------------------

    async def fetch_closes(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, Tuple[List[date], List[float]]]:
        """The run's codes' trailing closes (oldest-first), with the
        engines' own OHLC-estimated-row exclusion — the σ ladder + the
        synthetic-day value recompute's ONE price history."""
        base, price_expr = PRICE_SOURCE[sec_type]
        # strategy/forecast_next_day/closes
        view = render_sql_view(
            "strategy/forecast_next_day/closes",
            price_base=frag(base),
            price_expr=frag(price_expr),
            ohl_est_filter=frag(OHL_EST_FILTER[sec_type]),
            codes=codes,
            row_limit=CLOSE_ROW_LIMIT,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        out: Dict[str, Tuple[List[date], List[float]]] = {}
        for r in rows:
            dates, closes = out.setdefault(r["code"], ([], []))
            dates.append(r["date"])
            closes.append(r["close"])
        return out

    # -- the bar histories -------------------------------------------------

    async def fetch_rsi_history(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, DatedColumns]:
        """The trailing analysis.mov_ave_rsi rows per window (oldest-
        first, None-free not guaranteed — thin warmup rows carry NULL
        rsi) — the mov_rsi bars' input."""
        rsi_raw = ",\n               ".join(
            f"r.rsi_{w}days::float8 AS rsi_{w}days" for w in sig_cfg.RSI_WINDOWS
        )
        names = [f"rsi_{w}days" for w in sig_cfg.RSI_WINDOWS]
        # strategy/forecast_next_day/rsi_history
        view = render_sql_view(
            "strategy/forecast_next_day/rsi_history",
            rsi_table=frag(RSI_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            row_limit=_RSI_ROW_LIMIT,
            rsi_raw_cols=frag(rsi_raw),
            rsi_cols=frag(", ".join(names)),
        )
        return _dated(await self._conn.fetch(view.sql, *view.params), names)

    async def fetch_money_flow_inputs(self, sec_type: str, codes: List[str]):
        """The run's codes' trailing source rows (oldest-first) for the
        money-flow families' SYNTHETIC-DAY value recompute: (close,
        high, low, trading_amount, is_ohl_estimated) raw — the TP /
        validity conventions (published range vs close, turnover > 0)
        live in values.py. UNLIKE the closes ladder the OHLC-estimated
        rows STAY (they are valid close_volume money-flow rows). The
        amount rides the shared AMT_SOURCE: index/industry on the base
        table, ETF/stock on their *_liquidity_margin LEFT JOIN (the
        2026-12-13 stock-forecast UndefinedColumnError fix)."""
        base, _ = PRICE_SOURCE[sec_type]
        amt_join, amt_expr = AMT_SOURCE[sec_type][0], AMT_SOURCE[sec_type][1]
        # strategy/forecast_next_day/money_flow_inputs
        view = render_sql_view(
            "strategy/forecast_next_day/money_flow_inputs",
            price_base=frag(base),
            amt_join=frag(amt_join),
            amt_expr=frag(amt_expr),
            codes=codes,
            row_limit=_MF_INPUT_ROW_LIMIT,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        out: Dict[str, list] = {}
        for r in rows:
            out.setdefault(r["code"], []).append((
                r["close"], r["high"], r["low"],
                r["trading_amount"], bool(r["is_ohl_estimated"])))
        return out

    async def fetch_money_flow_history(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, DatedColumns]:
        """The trailing analysis.mov_ave_money_flow rows (oldest-first):
        the mfi columns of the tail grid's windows (``MFI_ENTRY_WINDOWS``
        — the mfi bars' input) and the vwap band's ``vwap_20_dev`` (the
        stretch cells' STORED value on real days — the episode K-absorb
        reads it; the synthetic day recomputes it, values.vwap_dev).
        Thin warmup rows carry NULLs."""
        mfi_raw = ",\n               ".join(
            f"m.mfi_{w}::float8 AS mfi_{w}" for w in sig_cfg.MFI_ENTRY_WINDOWS
        )
        names = [f"mfi_{w}" for w in sig_cfg.MFI_ENTRY_WINDOWS] + ["vwap_20_dev"]
        # strategy/forecast_next_day/money_flow_history
        view = render_sql_view(
            "strategy/forecast_next_day/money_flow_history",
            mf_table=frag(MF_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            row_limit=_MF_ROW_LIMIT,
            mf_raw_cols=frag(mfi_raw),
            mf_cols=frag(", ".join(names[:-1])),
        )
        return _dated(await self._conn.fetch(view.sql, *view.params), names)

    async def fetch_momentum_history(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, DatedColumns]:
        """The trailing FIXED-ANCHOR momentum axes as log-return series
        (oldest-first) — the momentum bars' + depth normalizer's input.
        ln(1.0 + momentum) — the family fetch's own boundary transform
        — rides the column fragment, over the rows the family fetch
        itself admits (the momentum row's base bar: close NOT NULL, not
        OHLC-estimated — an estimated bar may carry a 0.0 close, i.e.
        momentum -1.0 and ln(0))."""
        base, _ = PRICE_SOURCE[sec_type]
        logret_raw = ",\n               ".join(
            f"ln(1.0 + m.momentum_{axis}::float8) AS logret_{axis}"
            for axis in _MOMENTUM_ANCHOR_AXES
        )
        names = [f"logret_{axis}" for axis in _MOMENTUM_ANCHOR_AXES]
        # strategy/forecast_next_day/momentum_history
        view = render_sql_view(
            "strategy/forecast_next_day/momentum_history",
            momentum_table=frag(MOMENTUM_TABLE),
            price_base=frag(base),
            ohl_est_filter=frag(OHL_EST_FILTER[sec_type]),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            row_limit=_MOMENTUM_ROW_LIMIT,
            logret_raw_cols=frag(logret_raw),
            logret_cols=frag(", ".join(names)),
        )
        return _dated(await self._conn.fetch(view.sql, *view.params), names)

    async def fetch_vol_history(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, DatedColumns]:
        """The trailing realized-vol panel rows (oldest-first) — the
        volatility bars' + depth normalizer's input."""
        names = ["hv_20", "ewma_vol"]
        # strategy/forecast_next_day/vol_history
        view = render_sql_view(
            "strategy/forecast_next_day/vol_history",
            vol_table=frag(VOL_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            row_limit=_VOL_ROW_LIMIT,
        )
        return _dated(await self._conn.fetch(view.sql, *view.params), names)

    async def fetch_ema_history(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, Tuple[List[float], List[float]]]:
        """The trailing typical-EMA rows (oldest-first) — the macd
        recompute's input."""
        # strategy/forecast_next_day/ema_history
        view = render_sql_view(
            "strategy/forecast_next_day/ema_history",
            tech_stats_table=frag(_tech_stats_table(sec_type)),
            codes=codes,
            row_limit=_EMA_ROW_LIMIT,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        out: Dict[str, Tuple[List[float], List[float]]] = {}
        for r in rows:
            e12, e26 = out.setdefault(r["code"], ([], []))
            e12.append(r["ema12"])
            e26.append(r["ema26"])
        return out

    # -- the cells + day context -------------------------------------------

    async def fetch_active_cells(
        self, sec_type: str, codes: List[str], as_of: date,
    ) -> Dict[str, List[dict]]:
        """The run's codes' ACTIVE RULE CELLS of the scenario-evaluable
        families (is_valid trading cells, wait + portfolio tiers
        excluded), post-processed like the live tier's fetch: labels
        decoded, bar_def/confidence parsed, the confidence base
        (base_pct) + starvation scale (sample_scale) merged into the
        confidence dict, window coerced int. Grouped per code."""
        type_codes = [SIGNAL_TYPE_CODE[t] for t in SCENARIO_FAMILIES]
        # strategy/forecast_next_day/active_cells
        view = render_sql_view(
            "strategy/forecast_next_day/active_cells",
            signals_table=frag(SIGNALS_TABLE),
            perf_table=frag(SIGNAL_PERFORMANCE_TABLE),
            as_of=as_of,
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            signal_type_codes=type_codes,
            wait_code=frag(str(ACTION_CODE["wait"])),
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        out: Dict[str, List[dict]] = {}
        for r in rows:
            rec = dict(r)
            rec["signal_type"] = SIGNAL_TYPE_LABEL.get(
                rec["signal_type"], rec["signal_type"],
            )
            rec["signal_sub_type"] = SIGNAL_SUB_TYPE_LABEL.get(
                rec["signal_sub_type"], rec["signal_sub_type"],
            )
            rec["action_label"] = ACTION_LABEL[rec["action"]]
            for key in ("bar_def", "confidence"):
                if isinstance(rec.get(key), str):
                    rec[key] = json.loads(rec[key])
            conf = rec["confidence"] \
                if isinstance(rec["confidence"], dict) else {}
            base_pct = rec.pop("base_pct", None)
            if base_pct is not None:
                conf = {**conf, "base_pct": float(base_pct)}
            sample_scale = rec.pop("sample_scale", None)
            if sample_scale is not None:
                conf = {**conf, "sample_scale": float(sample_scale)}
            rec["confidence"] = conf
            if rec["window"] is not None:
                rec["window"] = int(rec["window"])
            if rec.get("k") is not None:
                rec["k"] = float(rec["k"])
            out.setdefault(rec["code"], []).append(rec)
        return out

    async def fetch_day_context(
        self, sec_type: str, codes: List[str], anchor: date,
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        """The run's codes' day-context inputs at the anchor: the
        latest trend_days trend at-or-before the anchor (missing → the
        code is out — no cell can match) and the anchor's own
        market_regimes label (missing → 0 calm, the engine's own
        regime-join default)."""
        # strategy/forecast_next_day/trend_state
        trend_view = render_sql_view(
            "strategy/forecast_next_day/trend_state",
            trend_days_table=frag(TREND_DAYS_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            on_date=anchor,
        )
        trend_rows = await self._conn.fetch(
            trend_view.sql, *trend_view.params,
        )
        trends = {r["code"]: r["trend"] for r in trend_rows}
        # strategy/forecast_next_day/regime_state
        regime_view = render_sql_view(
            "strategy/forecast_next_day/regime_state",
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            on_date=anchor,
        )
        regime_rows = await self._conn.fetch(
            regime_view.sql, *regime_view.params,
        )
        regimes = {r["code"]: r["regime"] for r in regime_rows}
        return trends, regimes

    async def fetch_recent_trends(
        self, sec_type: str, codes: List[str], since: date,
    ) -> Dict[str, List[Tuple[date, int]]]:
        """The run's codes' trend_days rows since ``since`` (each
        ``(date, trend)``, ascending) — the trend-aware K-absorb's
        reading of the trend a recent breach day sat in."""
        # strategy/forecast_next_day/recent_trends
        view = render_sql_view(
            "strategy/forecast_next_day/recent_trends",
            trend_days_table=frag(TREND_DAYS_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            since=since,
        )
        out: Dict[str, List[Tuple[date, int]]] = {}
        for r in await self._conn.fetch(view.sql, *view.params):
            out.setdefault(r["code"], []).append((r["date"], r["trend"]))
        return out

    async def fetch_tier_horizon(
        self, sec_type: str, codes: List[str], through: date,
    ) -> Dict[str, date]:
        """The run's codes' SIGNALS-TIER horizon — the date of each
        code's latest trend_days row at-or-before ``through`` (the last
        bar whose family events the analysis_signals step recorded for
        it; a code with no row is absent — the caller reads that as the
        anchor). The decision identity's inputs horizon
        (:class:`~strategy.forecast_next_day.writer.ModelConfig.
        inputs_through`)."""
        # strategy/forecast_next_day/tier_horizon
        view = render_sql_view(
            "strategy/forecast_next_day/tier_horizon",
            trend_days_table=frag(TREND_DAYS_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            through=through,
        )
        return {r["code"]: r["date"]
                for r in await self._conn.fetch(view.sql, *view.params)}

    # -- the strategy's event pools -----------------------------------------

    async def fetch_event_confidences(
        self, sec_type: str, codes: List[str], families: Sequence[str],
    ) -> Dict[Tuple[str, str, str], Tuple[List, List[int]]]:
        """The SIGNAL NORMALIZATION's rank pools: for every (code,
        family, side) the ``(dates, confidences)`` of the events the
        strategy's fetch picks up — the SAME DISTINCT ON (code, date)
        lowest-sub-type pick of ``history_signals`` (standalone tier,
        buy / sell, confidence ≥ 0) the collector's event legs read.
        The confidences ascend; the dates ride aligned with them so
        the ranker can bound the pool to the 5y lookback cap of the
        anchor. Keyed ``(code, family, action label)``."""
        # strategy/forecast_next_day/event_confidences
        view = render_sql_view(
            "strategy/forecast_next_day/event_confidences",
            events_table=frag(SIGNAL_EVENTS_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
            signal_type_codes=[SIGNAL_TYPE_CODE[t] for t in families],
            actions=[ACTION_CODE["buy"], ACTION_CODE["sell"]],
        )
        out: Dict[Tuple[str, str, str], Tuple[List, List[int]]] = {}
        for r in await self._conn.fetch(view.sql, *view.params):
            family = SIGNAL_TYPE_LABEL.get(r["signal_type"], r["signal_type"])
            out[(r["code"], family, ACTION_LABEL[r["action"]])] = (
                list(r["dates"]),
                [int(v) for v in r["confidences"]],
            )
        return out

    async def fetch_analysis_horizon(self, sec_type: str) -> Optional[date]:
        """The sec_type's ANALYSIS HORIZON (max date on the
        mov_ave_spreads_detail build, or debt_roof_floor_lines for debt) —
        the strategy runner's own cap: the forecast anchors on the same
        last bar the strategy run can decide on."""
        if sec_type == "debt":
            from strategy._common.debt_series import DebtSeriesLoader

            return await DebtSeriesLoader(self._conn).fetch_horizon()
        # strategy/forecast_next_day/analysis_horizon
        view = render_sql_view(
            "strategy/forecast_next_day/analysis_horizon",
            detail_table=frag("analysis.mov_ave_spreads_detail"),
            sec_type=SEC_TYPE_CODE[sec_type],
        )
        return await self._conn.fetchval(view.sql, *view.params)

    # -- the incremental input ----------------------------------------------

    async def fetch_existing_anchors(
        self, sec_type: str, codes: List[str],
    ) -> Dict[str, ExistingForecast]:
        """The run's codes' latest registered forecast — the incremental
        skip's input: its anchor, and the model config its decision rows
        were made under (None = rows of the retired rule-cell logic)."""
        # strategy/forecast_next_day/existing_anchors
        view = render_sql_view(
            "strategy/forecast_next_day/existing_anchors",
            sec_type=SEC_TYPE_CODE[sec_type],
            codes=codes,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        return {
            r["code"]: ExistingForecast(
                anchor_date=r["anchor_date"],
                model_config=r["model_config"],
            )
            for r in rows
        }

    # -- the pre-write purges -------------------------------------------------

    async def purge_scope(
        self, sec_type: str, codes: List[str],
    ) -> None:
        """--force: drop the run's codes' rows before regenerating."""
        write = render_sql_write(
            "strategy/forecast_next_day/writer/forecast_next_day/"
            "purge_scope",
            SEC_TYPE_CODE[sec_type], codes,
        )
        await self._conn.execute(write.sql, *write.params)

    async def purge_anchors(
        self, sec_type: str, codes: List[str], anchors: List[date],
    ) -> None:
        """The narrow purge: drop exactly each code's given anchor rows
        before regenerating them (a constituent row a previous pass
        registered beyond today's count must not linger), leaving the
        codes' earlier anchors — the forecast history — in place.
        ``codes`` and ``anchors`` pair positionally."""
        if not codes:
            return
        if len(codes) != len(anchors):
            raise ValueError(
                f"purge_anchors: {len(codes)} code(s) vs {len(anchors)} "
                f"anchor(s) — the lists pair positionally")
        write = render_sql_write(
            "strategy/forecast_next_day/writer/forecast_next_day/"
            "purge_anchors",
            SEC_TYPE_CODE[sec_type], list(codes), list(anchors),
        )
        await self._conn.execute(write.sql, *write.params)


__all__ = ["DatedColumns", "ExistingForecast", "ForecastFetch"]
