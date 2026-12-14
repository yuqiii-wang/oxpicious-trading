"""The money-flow families' value source (analysis.analysis_signals.
fetch.inputs._money_flow, 2026-12-07): the ma-spread pipeline's
money-flow value table ``analysis.mov_ave_money_flow`` (the daily
money_flow step — rolling / month-anchored VWAP with its sigma band,
the Money Flow Index, the Chaikin Money Flow, the A/D money flow volume
+ the Chaikin oscillator, each row stamped with the OHLCV input mode its
source carried) LEFT JOINed per (sec_type, code, date) onto the base
OHLCV frame.

The four families (vwap / mfi / cmf / ad) share this ONE fetch shape —
each label runs its own entries over its own prepared frame (the
registry's one-fetch-per-family contract). The family trades the
SECURITY ITSELF (the crowdedness/volatility precedent): the indicator
columns are the TRIGGER, the fetch's ``price`` the response axis.

WHAT EACH FAMILY NEEDS of the OHLCV inputs (the table's input_mode —
'ohlcv_input' label domain): VWAP / MFI need turnover only (the typical
price falls back to the close where the range is not published); CMF /
A-D also the published high/low. Rows without the inputs carry NULL
indicators — no trigger can fire there (the engines' masks fill before
compare). UNLIKE the OHLC-derived families the estimated rows are NOT
excluded here: a close + turnover source with synthesized bars rides the
frame (its VWAP / MFI are computable), and ``input_mode`` says what each
row carries.

Universe (resolve_money_flow_universe): the REQUESTED codes intersected
with the codes whose money-flow rows carry the family's inputs (the
data-driven-universe precedent applied ON TOP of the --codes scope, so
--codes test still works) — a code without them can never trigger.
"""
from __future__ import annotations

import pandas as pd

from _common.labels import SEC_TYPE_CODE
from _common.build_commons import rec_cols
from _common.sql_views import frag, render_sql_view

from analysis.analysis_signals import config as cfg
from analysis.mov_ave_spread.config import PRICE_SOURCE

from ._shared import (
    PATTERN_TABLE,
    PX_VOL_TABLE,
    amt_ratio_fragments,
    fetch_lateral_input_rows,
    finalize_input_frame,
)

# the money-flow families' value source (the ma-spread money_flow step)
MONEY_FLOW_TABLE = "analysis.mov_ave_money_flow"

# the fetched vocabulary — the ctor shape (every indicator the four
# families' rules read + the day-0 boost axes; amt_ratio is appended)
_MF_FETCH_COLUMNS = [
    "code", "date", "price", "low", "high",
    "vwap_20", "vwap_60", "vwap_month", "vwap_20_sd", "vwap_20_dev",
    "mfi_6", "mfi_10", "mfi_14", "mfi_20",
    "ad_mfv", "cmf_10", "cmf_20", "cmf_50", "ad_osc", "input_mode",
    "pattern", "vol_state", "px_speed",
]

# the low / high expressions per sec_type — the ma-spread source frame's
# convention (ETF: the ADJUSTED bounds, consistent with its price); the
# default is the base table's own columns
_RANGE_EXPR = {
    "etf": ("COALESCE(a.adj_low, b.low)", "COALESCE(a.adj_high, b.high)"),
}
_DEFAULT_RANGE_EXPR = ("b.low", "b.high")

# a base row without a money-flow row (the step has not built it yet)
_INPUT_MODE_MISSING = -1


async def resolve_money_flow_universe(conn, sec_type: str, label: str,
                                      codes: list[str]) -> list[str]:
    """The money-flow family's universe: the REQUESTED codes with at
    least one money-flow row that carries the family's inputs (the
    ready predicate — config MONEY_FLOW_READY_SQL). The requested scope
    narrows it (an explicit / test scope stays small); the data decides
    who can trigger. Sorted; empty for an unknown sec_type."""
    st_code = SEC_TYPE_CODE.get(sec_type)
    if st_code is None or not codes:
        return []
    # analysis/analysis_signals/fetch/inputs/_money_flow/
    # money_flow_universe
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_money_flow/"
        "money_flow_universe",
        sec_type_code=st_code,
        ready=frag(cfg.MONEY_FLOW_READY_SQL[label]),
        codes=sorted(codes),
    )
    rows = await conn.fetch(view.sql, *view.params)
    return sorted(r["code"] for r in rows)


async def fetch_money_flow_inputs(conn, sec_type: str,
                                  codes: list[str]) -> pd.DataFrame:
    """The money-flow families' joined long-format input frame — the
    base OHLCV frame with analysis.mov_ave_money_flow LEFT JOINed per
    (sec_type, code, date): one row per (code, date), the price in the
    mov_ave_spread convention (the response axis), the low / high (the
    vwap bounce / reject legs), every indicator column (NULL where the
    row's source lacks the inputs or the step has no row),
    input_mode (int8, -1 where the step has no row), the day-0
    ohlcv-boost axis columns (int8 codes, AXIS_MISSING where the axis
    store has no row) and the turnover-climax amt ratio.

    NO date bounds — each code's FULL history is fetched (the adaptive
    tail bars and the divergences need every row; forward changes need
    post-trigger prices). All numerics cast ::float8, the date
    epoch-converted — the frame the engine receives is
    cudf-representable from construction."""
    if not codes:
        return pd.DataFrame(columns=_MF_FETCH_COLUMNS)
    base, price_expr = PRICE_SOURCE[sec_type]
    low_expr, high_expr = _RANGE_EXPR.get(sec_type, _DEFAULT_RANGE_EXPR)
    st_code = SEC_TYPE_CODE[sec_type]
    amt_select, amt_joins = amt_ratio_fragments(
        sec_type, amount_alias="b")
    # analysis/analysis_signals/fetch/inputs/_money_flow/money_flow_inputs
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_money_flow/"
        "money_flow_inputs",
        codes=sorted(codes),
        price_expr=frag(price_expr),
        low_expr=frag(low_expr),
        high_expr=frag(high_expr),
        base_table=frag(base),
        mf_table=frag(MONEY_FLOW_TABLE),
        sec_type_code=frag(str(st_code)),
        pattern_table=frag(PATTERN_TABLE),
        px_vol_table=frag(PX_VOL_TABLE),
        amt_select=frag(amt_select),
        amt_joins=frag(amt_joins),
    )
    rows = await fetch_lateral_input_rows(conn, view.sql, codes)
    if not rows:
        return pd.DataFrame(columns=_MF_FETCH_COLUMNS)
    df = pd.DataFrame(
        rec_cols(rows), columns=_MF_FETCH_COLUMNS + ["amt_ratio"],
    )
    df = finalize_input_frame(df)
    # the input mode as an int8 code; a base row without a money-flow
    # row reads as the MISSING sentinel (never one of the four modes)
    df["input_mode"] = pd.to_numeric(
        df["input_mode"], errors="coerce",
    ).fillna(_INPUT_MODE_MISSING).astype("int8")
    return df
