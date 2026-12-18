"""The CUSTOM rules tier's input fetch (analysis.analysis_signals.custom
.fetch, 2026-12-10): the base OHLCV frame's open + close per (code,
date) — the open_close_gap rule's only inputs — from the mov_ave_spread
PRICE_SOURCE convention (ETF reads the ADJUSTED open/close pair so the
gap never mixes price spaces on split days) with the OHLC-estimated
exclusion (an estimated open is not a real gap).

SINCE 2026-12-12 (user-directed "update to EMA6 ... there is existing
EMA6 in analysis so do not duplicate calculation"): the frame also
carries the PRECOMPUTED ``ema6`` — stats.{sec_type}_tech_stats.ema6
LEFT JOINed per (code, date), the macd family's value-source precedent
(ONE EMA construction in the repo, read never recomputed; the two
ema6_* rules' slope MA). NULL where the tech_stats build has no row
yet (a base row newer than the last build) — the engine treats a NULL
slope as a run break, so no trigger invents there. ETF's tech_stats
EMAs are adjusted-close based — the same space the adjusted pair
reads. The stored column is NUMERIC(18,4) (4-decimal build
resolution).

SINCE 2026-12-13 (user-directed "study improvements ... by adding more
conditions to improve signal performance"): the frame also carries the
TRIGGER-DAY columns the rules' added conditions read — the day's
``high`` / ``low`` (its close position inside the day's range; ETF reads
the ADJUSTED bounds, the ma-spread source frame's convention — the same
space as its adjusted open/close pair) and its ``trading_amount`` (the
day's turnover; the engine judges it against its own trailing 20-row
mean — NOT the house 252-row turnover-climax ratio, which measures a
different thing: the two bases flag mostly different days). The amount
source is the house AMOUNT_SOURCE: indices carry trading_amount on their
base stats row, etf / stock amounts live in the separate liquidity-margin
stores (LEFT JOINed per (code, date); NULL where the store has no row —
the engine reads no turnover there and never drops a fire on a missing
reading).

NO date bounds — each requested code's FULL history is fetched (the
slope runs and the trailing sigma need every traded row; the evidence
blend needs post-trigger closes). All numerics cast ::float8, the
date epoch-converted — the frame the engine receives is
cudf-representable from construction.
"""
from __future__ import annotations

import pandas as pd

from _common.df_utils import epoch_col_to_dt64
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import frag, render_sql_view

from analysis.mov_ave_spread.config import OHL_EST_FILTER, PRICE_SOURCE

# the open/close expressions per sec_type — ONE price space per code
# (the ETF pair rides the adjustment join PRICE_SOURCE's base already
# carries; raw open vs adjusted close would corrupt the gap).
_OPEN_CLOSE_EXPR = {
    "index": ("b.open", "b.close"),
    "etf": ("COALESCE(a.adj_open, b.open)", "COALESCE(a.adj_close, b.close)"),
    "stock": ("b.open", "b.close"),
}

# the low / high expressions per sec_type — the same price space (ETF:
# the ADJUSTED bounds, the ma-spread source frame's convention); the
# default is the base table's own columns
_RANGE_EXPR = {
    "etf": ("COALESCE(a.adj_low, b.low)", "COALESCE(a.adj_high, b.high)"),
}
_DEFAULT_RANGE_EXPR = ("b.low", "b.high")

# the alias of the liquidity-margin join carrying trading_amount where
# the base stats row has none (etf / stock)
_AMOUNT_ALIAS = "m"

# the ema6 source (the builds' precomputed typical EMA — the macd
# family's value-source table)
_TECH_STATS_TABLE = "stats.{sec_type}_tech_stats"

# the fetched vocabulary (the ctor shape)
CUSTOM_FETCH_COLUMNS = [
    "code", "date", "open", "high", "low", "close", "trading_amount", "ema6",
]


async def fetch_custom_inputs(conn, sec_type: str,
                              codes: list[str]) -> pd.DataFrame:
    """The CUSTOM tier's input frame — one row per (code, date) with
    the open + close pair in the sec_type's own price space, the day's
    high / low + trading_amount (the trigger-day conditions' inputs),
    and the PRECOMPUTED ``ema6`` (stats.{sec_type}_tech_stats, LEFT
    JOINed — NULL before the tech_stats build reaches the row), the
    OHLC-estimated rows excluded. Full history per code, sorted by
    (code, date) ascending — the layout the engine's grouped ops and
    the walk-back boundary assume."""
    if not codes:
        return pd.DataFrame(columns=CUSTOM_FETCH_COLUMNS)

    base, _ = PRICE_SOURCE[sec_type]
    open_expr, close_expr = _OPEN_CLOSE_EXPR[sec_type]
    low_expr, high_expr = _RANGE_EXPR.get(sec_type, _DEFAULT_RANGE_EXPR)
    from analysis.analysis_signals.fetch.inputs._shared import (
        AMOUNT_ON_BASE,
        AMOUNT_SOURCE,
        fetch_lateral_input_rows,
    )
    if sec_type in AMOUNT_ON_BASE:
        # the amount rides the base stats row (indices) — no join
        amount_expr, amount_join = "b.trading_amount", ""
    else:
        amount_expr = f"{_AMOUNT_ALIAS}.trading_amount"
        amount_join = (
            f"LEFT JOIN {AMOUNT_SOURCE[sec_type]} {_AMOUNT_ALIAS}\n"
            f"                   ON {_AMOUNT_ALIAS}.code = req.code "
            f"AND {_AMOUNT_ALIAS}.date = b.date")
    # analysis/analysis_signals/custom/custom_inputs
    view = render_sql_view(
        "analysis/analysis_signals/custom/custom_inputs",
        codes=sorted(codes),
        base_table=frag(base),
        open_expr=frag(open_expr),
        high_expr=frag(high_expr),
        low_expr=frag(low_expr),
        close_expr=frag(close_expr),
        amount_expr=frag(amount_expr),
        amount_join=frag(amount_join),
        tech_stats_table=frag(_TECH_STATS_TABLE.format(sec_type=sec_type)),
        ohl_est_filter=frag(OHL_EST_FILTER[sec_type]),
    )
    rows = await fetch_lateral_input_rows(conn, view.sql, codes)
    if not rows:
        return pd.DataFrame(columns=CUSTOM_FETCH_COLUMNS)

    from _common.build_commons import rec_cols
    df = pd.DataFrame(rec_cols(rows), columns=CUSTOM_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


# the CONFLICT rules' regular-fire view (the scope's positive
# history_signals rows — the compounding cancel's evidence)
_REGULAR_FIRES_VIEW = "analysis/analysis_signals/custom/regular_fires"


async def fetch_regular_fires(conn, sec_type: str,
                              codes: list[str]) -> pd.DataFrame:
    """The scope's REGULAR-family fire rows (code, date, action) — the
    CONFLICT no-action rules' second input (2026-12-16): the positive
    analysis_signals.history_signals rows (confidence >= 0, actions
    buy/sell — the wait rows and the negative-confidence REJECT tier
    excluded) of the requested codes. The conflict mark is a same-code
    same-day state: a custom rule's fire whose day an OPPOSITE-side
    regular signal fired on the SAME security, so the read passes the
    run's own codes (the scope passed is the scope held). A missing /
    empty read = no regular evidence — the rules mark nothing (an honest
    absence), never an invented mark."""
    if not codes:
        return pd.DataFrame(columns=["code", "date", "action"])
    view = render_sql_view(
        _REGULAR_FIRES_VIEW,
        sec_type_code=SEC_TYPE_CODE[sec_type],
        codes=sorted(set(codes)),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=["code", "date", "action"])
    from _common.build_commons import rec_cols
    df = pd.DataFrame(rec_cols(rows), columns=["code", "date", "action"])
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


async def fetch_source_last_date(conn, sec_type: str) -> object | None:
    """The sec_type's newest base-bars date — the freshness pair's
    source side for the page's ad-hoc run button (max(date) on the
    PRICE_SOURCE base table with a close)."""
    base, _ = PRICE_SOURCE[sec_type]
    # the industry rename subquery would need a wrapper — out of scope:
    # the tier's sec_types never carry one
    return await conn.fetchval(
        f"SELECT max(date) FROM {base} WHERE close IS NOT NULL")
