"""The ma_cross family's value source (analysis.analysis_signals.
fetch.inputs._ma_cross) — the EXISTING mov_ave gap table (analysis.
mov_ave_spreads_detail; NO new analysis table, NO in-engine SMA — the
table's price_vs_ma{W} columns ARE the values).

(The former EMA-twin LEFT JOIN — the egap{20, 60, 120, 252} columns off
mov_ave_spreads_detail_ema — retired 2026-10-26: no EMA rule ever
graduated (the 2026-10-16 re-measure, the signals-biz-logic record)
and the EMA detail table's TYPICAL-EMA rebase dropped the
SMA-mirrored gap columns the join read.)
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from _common.labels import SEC_TYPE_CODE
from _common.build_commons import rec_cols
from _common.sql_views import frag, render_sql_view

from analysis.mov_ave_spread.config import PRICE_SOURCE

from ._shared import (
    PATTERN_TABLE,
    PX_VOL_TABLE,
    amt_ratio_fragments,
    fetch_lateral_input_rows,
    fetch_market_breadth,
    finalize_input_frame,
)

MA_GAP_TABLE = "analysis.mov_ave_spreads_detail"
_MA_GAP_WINDOWS = (20, 60, 120, 252)

_MA_FETCH_COLUMNS = ["code", "date", "price", "price_slope"] + [
    f"gap{w}" for w in _MA_GAP_WINDOWS
] + [
    "pattern", "vol_state", "px_speed", "amt_climax",
    # the market-level breadth state columns (MaBreadthEntry's values;
    # identical per date for every code — joined AFTER finalize)
    "mkt_breadth_ema10", "mkt_thrust", "mkt_9to1_up", "mkt_9to1_dn",
    "mkt_up_ratio", "mkt_dn_ratio",
]


async def fetch_ma_inputs(
    conn,
    sec_type: str,
    codes: list[str],
) -> pd.DataFrame:
    """The ma_cross family's joined long-format input frame: one row
    per (code, date) of the mov_ave_spreads_detail population — the
    table's own price_vs_ma{20, 60, 120, 252} gaps (::float8, NULL during
    the parent pipeline's warmup) + its price_slope (the deep kind's
    up-day leg) — with the mov_ave_spread PRICE convention (ETF
    adjusted close) LEFT JOINed from the base OHLCV table for the
    in-engine forward changes, plus the day-0 ohlcv-boost axis columns
    (pattern / vol_state / px_speed as int8 codes).
    KEYED ON THE DETAIL TABLE (the family's value source owns the
    population — e.g. 931594's OHLC-estimated back-history carries
    table gaps but only part of it passes the base tables' clean-row
    filters; the gaps ride those closes legitimately, the same rows
    the parent analysis published). NO lower date bound — streaks and
    episode iso-gaps read each code's full history arbitrarily far
    back; no upper bound (forward changes need post-snapshot prices).
    Rows without a base price are dropped (no forward changes)."""
    if not codes:
        return pd.DataFrame(columns=_MA_FETCH_COLUMNS)

    base, price_expr = PRICE_SOURCE[sec_type]
    st_code = SEC_TYPE_CODE[sec_type]
    gap_cols = ",\n               ".join(
        f"d.price_vs_ma{w}::float8 AS gap{w}" for w in _MA_GAP_WINDOWS
    )
    # the amt_ratio's 252d turnover-MA denominator rides the trading-
    # amount table's own t-join (the 2026-11-08 detail split moved the
    # amt columns off the gap table); the INDEX amount rides the base
    # stats alias b (the former b2 self-join re-probed the same table
    # this template already joins — monitor.sql_audit P3.1)
    amt_select, amt_joins = amt_ratio_fragments(
        sec_type, base_alias="d", amount_alias="b")
    # analysis/analysis_signals/fetch/inputs/_ma_cross/ma_inputs
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_ma_cross/ma_inputs",
        codes=sorted(codes),
        ma_gap_table=frag(MA_GAP_TABLE),
        price_expr=frag(price_expr),
        gap_cols=frag(gap_cols),
        base_table=frag(base),
        sec_type_code=frag(str(st_code)),
        pattern_table=frag(PATTERN_TABLE),
        px_vol_table=frag(PX_VOL_TABLE),
        amt_select=frag(amt_select),
        amt_joins=frag(amt_joins),
    )
    rows = await fetch_lateral_input_rows(conn, view.sql, codes)
    if not rows:
        return pd.DataFrame(columns=_MA_FETCH_COLUMNS)
    df = pd.DataFrame(
        rec_cols(rows),
        columns=[c for c in _MA_FETCH_COLUMNS
                 if c not in ("mkt_breadth_ema10", "mkt_thrust",
                              "mkt_9to1_up", "mkt_9to1_dn",
                              "mkt_up_ratio", "mkt_dn_ratio")]
        + ["amt_ratio"],
    )
    df = finalize_input_frame(df)
    # the market-level breadth states join per DATE (identical context
    # for every code — MaBreadthEntry's value columns)
    breadth = await fetch_market_breadth(conn, sec_type)
    if not breadth.empty:
        df = df.merge(breadth, on="date", how="left")
    else:
        for col in ("mkt_breadth_ema10", "mkt_up_ratio", "mkt_dn_ratio"):
            df[col] = float("nan")
        for col in ("mkt_thrust", "mkt_9to1_up", "mkt_9to1_dn"):
            df[col] = False
    return df


async def fetch_latest_ma_date(conn, sec_type: str) -> date | None:
    """The sec_type's latest available mov_ave gap data date (max(date)
    on analysis.mov_ave_spreads_detail) — the ma_cross family's
    ROLLING LATEST snapshot key (the data-keyed idempotence rule: the
    family's values come from that table, so its horizon is the key)."""
    return await conn.fetchval(
        f"SELECT max(date) FROM {MA_GAP_TABLE} "
        f"WHERE sec_type = $1",
        SEC_TYPE_CODE[sec_type],
    )
