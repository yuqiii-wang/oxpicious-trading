"""The seesaw (Stock-Bond See-Saw 股债跷跷板) family's value source
(analysis.analysis_signals.fetch.inputs._seesaw, 2026-12-07): the
index's own closes (the response axis, the mov_ave_spread convention)
+ the code's Wilder RSI(10/14) + per-code adaptive percentile bars
(the mov_rsi bar machinery, computed at this boundary from the base
closes — the boll_std in-engine precedent, one RSI construction in the
repo: analysis.trends._wilder_rsi) + the 10Y CGB yield series
(stats.debt_treasury) merged by date + the code's OWN see-saw gauge —
the rolling Pearson corr of (daily return, Δyield bp) over the
trailing windows (the analysis.debt_stock_bond_seesaw /
hedge_pairs-DEBT definition through the shared
``corr_from_running_sums``).

The family trades the SECURITY ITSELF; the yield series and the corr
gauge are the TRIGGER context (a market-level series joined per date —
the MaBreadthEntry market-level precedent). The universe is
INDEX-ONLY: the gauge's measured population is the indices (the
study's scope); etf/stock resolve empty and the family skips (the
volatility precedent).

Rows before the yield series starts (2020-01-02) or outside the corr
warm-up carry NULL gauges — no candidate mask can fire there.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from _common.df_utils import (
    corr_from_running_sums,
    grouped_rolling_agg,
    grouped_rolling_quantile,
    grouped_shift,
)
from _common.sql_views import frag, render_sql_view

from analysis.analysis_signals import config as cfg
from analysis.trends.trend_state import _wilder_rsi

from ._boll_std import fetch_boll_inputs
from ._shared import resolve_sec_type_universe

logger = logging.getLogger(__name__)

_TREASURY_TABLE = "stats.debt_treasury"


def bar_suffix(window: int) -> str:
    """The RSI window's column-name suffix: the classic RSI(14) keeps
    the legacy unsuffixed names (rsi_14days / _bar_b{p}); the faster
    RSI(10) suffixes its columns (_w10) — the _hedge_pairs convention."""
    return "" if window == 14 else f"_w{window}"


def seesaw_frame_columns() -> list[str]:
    """The POST-attach frame's vocabulary (the typed empty path)."""
    cols = ["code", "date", "price", "yld"]
    for w in cfg.SS_RSI_WINDOWS:
        suf = bar_suffix(w)
        cols.append(f"rsi_{w}days")
        cols += [f"_bar_b{p}{suf}" for p in cfg.SS_TAIL_PCTS]
        cols.append(f"_sd{suf}")
    cols += [f"ss_c{w}" for w, _ in cfg.SS_GAUGE_LADDER]
    return cols


async def resolve_seesaw_universe(conn, sec_type: str) -> list[str]:
    """The seesaw family's universe: INDEX-ONLY (the measured
    population; the gauge needs the code's own return series against
    the 10Y yield — etf/stock are not in the study's scope and resolve
    empty, the family skips). --codes is honored at the index sec_type
    (the run's scope, the test scope included)."""
    if sec_type != "index":
        logger.info("[seesaw] universe: sec_type %s carries no see-saw "
                    "population — skip (index-only family)", sec_type)
        return []
    codes = await resolve_sec_type_universe(conn, sec_type)
    logger.info("[seesaw] universe: %d index code(s) with close data",
                len(codes))
    return codes


async def fetch_seesaw_inputs(
    conn,
    sec_type: str,
    codes: list[str],
) -> pd.DataFrame:
    """The family's joined frame, one row per (code, date) sorted ASC:
    price (the response axis) + rsi_{w}days + the adaptive bottom-tail
    bars `_bar_b{p}{suf}` + the depth sigma `_sd{suf}` + the merged
    10Y yield `yld` (% — the yield-CHANGE leg of the gauge) + the
    see-saw corr columns `ss_c{W}`. Cudf-representable from
    construction (::float8 numerics, datetime64[us] dates)."""
    empty = pd.DataFrame(columns=seesaw_frame_columns())
    if not codes:
        return empty
    base = await fetch_boll_inputs(conn, sec_type, codes)
    if base.empty:
        return empty
    # the yield leg — one shared series merged by date (the market-level
    # trigger context; rows before its first publication carry NULL)
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_seesaw/yield_leg",
        treasury_table=frag(_TREASURY_TABLE),
        yield_col=frag(cfg.SS_YIELD_LEG),
    )
    yrows = await conn.fetch(view.sql, *view.params)
    if not yrows:
        logger.warning("[seesaw] no %s rows in %s — the gauge stays NULL "
                       "everywhere", cfg.SS_YIELD_LEG, _TREASURY_TABLE)
        return empty
    # the yield leg as a PROXIED frame (both merge sides the same class
    # — a REAL frame on either side is the `right must be a Series or
    # DataFrame` TypeError fallback, the 2026-12-07 valuation-step
    # layout warning): RAW HOST NUMPY arrays in the dict ctor (Series
    # values trip the GPU ctor probe — the 'Columns cannot contain
    # duplicate values' fallback); the date epoch-seconds →
    # datetime64[us] chain host-side exactly like epoch_col_to_dt64
    # (exact through [s] → [us])
    dates = (np.asarray([float(r["date"]) for r in yrows],
                        dtype="float64")
             .astype("datetime64[s]").astype("datetime64[us]"))
    vals = np.array([float(r["yld"]) for r in yrows], dtype="float64")
    yld = pd.DataFrame({"date": dates, "yld": vals})
    df = base.merge(yld, on="date", how="left")
    df = _attach_rsi_bars(df)
    df = _attach_seesaw_corr(df)
    return df


def _attach_rsi_bars(df: pd.DataFrame) -> pd.DataFrame:
    """The value columns, in place: the inline Wilder RSI per window
    (the analysis.trends kernel — the mov_ave_rsi contract) + the
    per-code adaptive percentile bars per tail and window (the mov_rsi
    engine's exact pattern: the trailing quantile SHIFTED one row — no
    look-ahead) + the depth normalizer (the RSI's own trailing sigma,
    same shift)."""
    keys = ["code"]
    for w in cfg.SS_RSI_WINDOWS:
        suf = bar_suffix(w)
        col = f"rsi_{w}days"
        df[col] = _wilder_rsi(df, w)
        # the RSI kernel's helper column always rides after the call
        df = df.drop(columns=["_trend_delta"])
        for p in cfg.SS_TAIL_PCTS:
            q = p / 100.0
            df[f"_bar_b{p}{suf}"] = grouped_shift(
                df.assign(_raw=grouped_rolling_quantile(
                    df, keys, col, cfg.SS_BAR_WINDOW_DAYS,
                    cfg.SS_BAR_MIN_PERIODS, q,
                )), keys, ["_raw"], out_names=["_s"], periods=1,
            )["_s"]
        df[f"_sd{suf}"] = grouped_shift(
            df.assign(_raw=grouped_rolling_agg(
                df, keys, col, cfg.SS_DEPTH_SIGMA_WINDOW,
                min_periods=cfg.SS_DEPTH_SIGMA_MIN, agg="std",
            )), keys, ["_raw"], out_names=["_sd"], periods=1,
        )["_sd"]
    return df


def _attach_seesaw_corr(df: pd.DataFrame) -> pd.DataFrame:
    """The code's OWN see-saw gauge per window, in place (`ss_c{W}`):
    the rolling Pearson corr of (daily return %, Δyield bp) over the
    trailing W rows — pairwise-complete (both legs masked to NaN where
    either is missing BEFORE the products), NULL below half the
    headline window of pairs. The StockBondSeesawStep / attach_pair_
    seesaw definition through the shared corr_from_running_sums (cuDF
    lacks rolling().corr())."""
    keys = ["code"]
    prev = grouped_shift(df.assign(_y=df["yld"]), keys, ["_y"],
                         out_names=["_yp"], periods=1)["_yp"]
    prev_p = grouped_shift(df.assign(_p=df["price"]), keys, ["_p"],
                           out_names=["_pp"], periods=1)["_pp"]
    ret = (df["price"] / prev_p - 1.0) * 100.0
    dy = (df["yld"] - prev) * 100.0
    both = ret.notna() & dy.notna()
    x = ret.where(both)
    y = dy.where(both)
    df["_sx"] = x
    df["_sy"] = y
    df["_sxx"] = x * x
    df["_syy"] = y * y
    df["_sxy"] = x * y
    min_n = cfg.SS_SEESAW_MIN_PAIRS
    for w, _ in cfg.SS_GAUGE_LADDER:
        sums = {c: grouped_rolling_agg(df, keys, c, w, min_periods=min_n,
                                       agg="sum")
                for c in ("_sx", "_sy", "_sxx", "_syy", "_sxy")}
        n = grouped_rolling_agg(df, keys, "_sx", w, min_periods=min_n,
                                agg="count")
        df[f"ss_c{w}"] = corr_from_running_sums(
            n, sums["_sx"], sums["_sy"], sums["_sxx"], sums["_syy"],
            sums["_sxy"], min_n)
    return df.drop(columns=["_sx", "_sy", "_sxx", "_syy", "_sxy"])
