"""Cross-family fetch vocabulary (analysis.analysis_signals.fetch.
inputs._shared) — the table-name constants, the active-code /
first-date lookups every family's input fetch rides on, and the
shared frame-finalize step (epoch float8 date → datetime64[us] +
the day-0 ohlcv-boost axis columns as int8 label codes) the
long-format family fetches end with. Family-specific fetchers live
in their own modules (_mov_rsi / _boll_std / _ma_cross / _momentum …).
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Set

import numpy as np

from _common.labels import AXIS_MISSING, PATTERN_CODE, SEC_TYPE_CODE
from _common.build_commons import (
    RECENT_TRADING_DAYS,
    fetch_codes_with_recent_data_async,
    recent_trading_day_cutoff,
)
from _common.df_utils import compute_emas, epoch_col_to_dt64, safe_columns
from _common.sql_views import frag, render_sql_view
import pandas as pd

from analysis.analysis_signals.config import (
    SEC_TYPE_IDENTITY_TABLE,
    UNCLASSIFIED_CLASS,
)
from analysis.analysis_signals import config as cfg

logger = logging.getLogger(__name__)

RSI_TABLE = "analysis.mov_ave_rsi"
# the mov_ave_spread momentum step's store (the momentum family's value
# source — log-return axes ln(1+momentum) computed at the fetch boundary)
MOMENTUM_TABLE = "analysis.mov_ave_momentum"
# the rf_break family's value source: the roof/floor LEVEL ESTIMATES
# (the donchian method's window-extreme rows are the breakout bars)
RF_ESTIMATE_TABLE = "analysis.mov_ave_spreads_roof_floor_estimates"
# the day-0 ohlcv-boost axis stores (_common/labels' axis codes): the
# classified OHLC pattern + the (vol_state, px_speed) amount/price-speed
# cell, LEFT JOINed per (sec_type smallint, code, date)
PATTERN_TABLE = "analysis.mov_ave_spreads_detail_ohlc_gaps"
PX_VOL_TABLE = "analysis.mov_ave_price_vs_amt"
# the turnover-climax axis's raw-amount source per sec_type (the base
# stats tables carry trading_amount for indices only; etf/stock amounts
# live in the liquidity-margin stores — the detail table's own
# trading_amt_ma* source tables)
AMOUNT_SOURCE = {
    "index": "stats.index_basic_stats",
    "etf": "stats.etf_liquidity_margin",
    "stock": "stats.stock_liquidity_margin",
}
# the 252d turnover-MA denominator (analysis.mov_ave_trading_amt.
# trading_amt_ma252 — the climax ratio's normal-turnover basis; the amt
# columns' single authoritative home since the 2026-11-08 detail split
# dropped the mirror off analysis.mov_ave_spreads_detail)
AMT_MA_TABLE = "analysis.mov_ave_trading_amt"

# the sec_types whose AMOUNT_SOURCE IS their base OHLCV table (the
# base-stats alias — ``b`` everywhere per PRICE_SOURCE): only these
# honor amt_ratio_fragments' ``amount_alias`` short-circuit. etf/stock
# amounts live in the SEPARATE liquidity-margin stores (the base basic
# stats tables carry no trading_amount), so those variants keep the b2
# join regardless.
AMOUNT_ON_BASE = frozenset({"index", "industry"})

# True first-data-date source per sec_type (the base OHLCV table — the
# same rows the input fetch admits via b.close IS NOT NULL).
_FIRST_DATE_SOURCE = {
    "index": "stats.index_basic_stats",
    "etf": "stats.etf_basic_stats",
    "stock": "stats.stock_basic_stats",
}


async def resolve_sec_type_universe(conn, sec_type: str) -> list[str]:
    """The sec_type's FULL emission universe (--codes 'all', the daily
    default since 2026-11-07, user-directed "only a small num of codes
    are run daily, now add for all indexes"): distinct codes with at
    least one clean-close row in the sec_type's base OHLCV table — the
    same admission filter the family fetches apply, so a code without
    closes is invisible to the families anyway. Sorted; empty for an
    unknown sec_type."""
    if sec_type not in _FIRST_DATE_SOURCE:
        return []
    # analysis/analysis_signals/fetch/inputs/_shared/sec_type_universe
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_shared/"
        "sec_type_universe",
        base_table=frag(_FIRST_DATE_SOURCE[sec_type]),
    )
    rows = await conn.fetch(view.sql, *view.params)
    codes = sorted(r["code"] for r in rows)
    logger.info(f"      universe: {len(codes):,} {sec_type} codes with "
                f"close data (--codes 'all')")
    return codes


def amt_ratio_fragments(sec_type: str, base_alias: str = "b",
                        ma_alias: str | None = None,
                        code_alias: str | None = None,
                        amount_alias: str | None = None) -> tuple[str, str]:
    """(select fragment, join fragment) for the turnover-climax axis:
    the day's raw trading_amount over its own 252d turnover MA. NULL-
    safe both legs (a missing amount or MA row → NULL → AXIS_MISSING
    once finalize_input_frame buckets it). ``ma_alias`` names an
    already-joined alias of AMT_MA_TABLE carrying trading_amt_ma252;
    the default joins the trading-amount table as ``t`` itself.
    ``code_alias`` overrides the alias providing ``.code`` (default
    ``base_alias`` — used by per-code LATERAL views whose outer ``req``
    carries the constant code so Postgres uses runtime partition pruning
    + Merge Left Join instead of per-row nested-loop probes).
    ``amount_alias`` names an alias ALREADY in the query that carries
    AMOUNT_SOURCE[sec_type]'s ``trading_amount`` — pass the base stats
    alias (``b`` everywhere per PRICE_SOURCE) for the index frames,
    whose amount source IS the base table: the b2 self-join re-probed
    the identical PK row per fetched row (monitor.sql_audit P3.1 —
    12-15% of every index-variant frame call, and ma_cross joined the
    table twice). Omit it where no such alias exists (rf_break's
    estimates-driven lateral) or where the amount lives in a DIFFERENT
    store (etf/stock — the liquidity-margin tables), and the b2 join
    is emitted as before."""
    st_code = SEC_TYPE_CODE[sec_type]
    c_alias = code_alias or base_alias
    if ma_alias is None:
        ma_join = (f"LEFT JOIN {AMT_MA_TABLE} t "
                   f"ON t.sec_type = {st_code} "
                   f"AND t.code = {c_alias}.code "
                   f"AND t.date = {base_alias}.date")
        denom = "NULLIF(t.trading_amt_ma252, 0)"
    else:
        ma_join = ""
        denom = f"NULLIF({ma_alias}.trading_amt_ma252, 0)"
    if amount_alias and sec_type in AMOUNT_ON_BASE:
        amount_col = f"{amount_alias}.trading_amount"
        joins = ma_join
    else:
        amount_col = "b2.trading_amount"
        joins = (
            f"LEFT JOIN {AMOUNT_SOURCE[sec_type]} b2 "
            f"ON b2.code = {c_alias}.code AND b2.date = {base_alias}.date"
        ) + (f"\n        {ma_join}" if ma_join else "")
    select = f"({amount_col}::float8 / {denom})::float8 AS amt_ratio"
    return select, joins


# Chunk size per SQL round trip (2026-12-09): the family input fetches'
# shared per-code LATERAL fetch (the rf_break precedent, _rf_break.py —
# measured 15.5s → 0.96s on the 10 test codes) rides <=32-code chunks:
# each chunk touches only its own codes' hash partitions (every partner
# scan is ONE runtime-pruned index range per code — no full-slice hash
# joins, no per-row 32-partition appends) and releases all
# AccessShareLocks on the replica between chunks, preventing long
# single-query lock holds from tripping max_standby_streaming_delay
# (SQLSTATE 40001). Chunks are code-disjoint over ``sorted(codes)`` and
# each chunk's result is code-major ORDER BY code, date, so
# concatenation preserves the exact global row order the former flat
# ANY($1) fetch returned (row-level md5-verified per family, 2026-12-09).
_FETCH_CODE_CHUNK = 32


async def fetch_lateral_input_rows(
    conn,
    sql: str,
    codes: list[str],
    params_pre: tuple = (),
) -> list:
    """Run a per-code-LATERAL family input fetch in _FETCH_CODE_CHUNK
    code chunks (the shared engine behind the family input views —
    see _FETCH_CODE_CHUNK for the plan + lock rationale). ``sql`` binds
    the chunk's codes as its FIRST positional argument ($1 — the
    req(code) CTE's unnest, first slot in the template text);
    ``params_pre`` binds the template's other value args in their text
    order AFTER it. Returns the concatenated row list in the flat
    fetch's exact (code, date) order."""
    codes = sorted(codes)
    rows: list = []
    for i in range(0, len(codes), _FETCH_CODE_CHUNK):
        chunk = codes[i:i + _FETCH_CODE_CHUNK]
        rows.extend(await conn.fetch(sql, chunk, *params_pre))
    return rows


def finalize_input_frame(df: pd.DataFrame) -> pd.DataFrame:
    """The long-format family fetches' shared final step, in place:
    epoch float8 → datetime64[us] (object python dates would poison
    every downstream op; the ::float8 SQL casts avoid Decimal) and the
    boost axes as int8 codes (strings never enter the frame — the
    label-code contract); missing store rows → AXIS_MISSING. Fetches
    that selected the amt_ratio column additionally get the bucketed
    turnover-climax code (0 normal / 1 heavy / 2 climax) and KEEP the
    raw ratio column — the no-action tier's thin-turnover rules read
    the continuous quantity (2026-11-28; the engines ignore the extra
    column, and the isolation md5 bar verifies the positive tables are
    unchanged)."""
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["pattern"] = df["pattern"].map(PATTERN_CODE) \
        .fillna(AXIS_MISSING).astype("int8")
    df["vol_state"] = df["vol_state"].fillna(AXIS_MISSING).astype("int8")
    df["px_speed"] = df["px_speed"].fillna(AXIS_MISSING).astype("int8")
    if "amt_ratio" in safe_columns(df):
        ratio = df["amt_ratio"]
        df["amt_climax"] = np.where(
            ratio.isna(), AXIS_MISSING,
            np.where(ratio >= cfg.AMT_CLIMAX_EXTREME, 2,
                     np.where(ratio >= cfg.AMT_CLIMAX_HEAVY, 1, 0)),
        ).astype("int8")
    return df


async def fetch_active_codes(conn, sec_type: str) -> Set[str]:
    """Codes with at least one identity-table row in the last
    RECENT_TRADING_DAYS trading days (delisted / suspended securities
    are excluded from the emission universe entirely)."""
    identity_table = SEC_TYPE_IDENTITY_TABLE[sec_type]
    cutoff = recent_trading_day_cutoff(RECENT_TRADING_DAYS)
    codes = await fetch_codes_with_recent_data_async(
        conn, identity_table, n_trading_days=RECENT_TRADING_DAYS,
    )
    logger.info(f"      pre-filter: {len(codes):,} {sec_type} codes have "
          f"data in the last {RECENT_TRADING_DAYS} trading days "
          f"(cutoff={cutoff.isoformat()})")
    return codes


async def fetch_first_dates(
    conn,
    sec_type: str,
    codes: list[str],
) -> dict[str, date]:
    """Per-code TRUE first data date (min(date) on the base OHLCV
    table with the same close IS NOT NULL filter the input fetch
    uses) — the live gate's input (a code joins a snapshot from its
    own first-data date)."""
    if not codes:
        return {}
    # analysis/analysis_signals/fetch/inputs/_shared/first_dates
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_shared/first_dates",
        base_table=frag(_FIRST_DATE_SOURCE[sec_type]),
        codes=sorted(codes),
    )
    rows = await conn.fetch(view.sql, *view.params)
    return {r["code"]: r["first_date"] for r in rows}


async def fetch_index_classes(
    conn,
    sec_type: str,
    codes: list[str],
) -> dict[str, str]:
    """Per-code PRIMARY classification industry (stats.sec_classification
    .industry_id — the finer L2 id: BROAD_SSE/BROAD_CSI/... for broad
    indices, SEMI/PHARMA_BROAD/... for sector indices) — the curve
    tier's slope pooling key (the 2026-10-06 per-index-class refinement:
    unlike families must not borrow each other's gradient; 2026-10-07:
    the pool key moved from the L1 sector_id to the L2 industry_id —
    pool within the industry, not the sector). Codes without a
    classification row map to UNCLASSIFIED_CLASS (their pooled slope
    stands or falls on its own significance)."""
    if not codes:
        return {}
    # analysis/analysis_signals/fetch/inputs/_shared/index_classes
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_shared/index_classes",
        sec_type=sec_type,
        codes=sorted(codes),
    )
    rows = await conn.fetch(view.sql, *view.params)
    found = {r["code"]: r["industry_id"] for r in rows}
    return {c: found.get(c, UNCLASSIFIED_CLASS) for c in codes}


# the market-level breadth state frame's columns (fetch_market_breadth)
_BREADTH_COLUMNS = [
    "date", "mkt_breadth_ema10", "mkt_thrust", "mkt_9to1_up",
    "mkt_9to1_dn", "mkt_up_ratio", "mkt_dn_ratio",
]


async def fetch_market_breadth(conn, sec_type: str) -> pd.DataFrame:
    """The sec_type's own MARKET-LEVEL breadth states, one row per
    trading date (the ma_cross breadth rules' value source, 2026-10-16):

      - adv/dec per date over EVERY clean-close code of the sec_type's
        base stats table (the whole universe — 493 index codes — not
        the requested family codes; breadth is a market property)
      - mkt_breadth_ema10 = the 10-session EMA of adv/(adv+dec), the
        day's ratio neutral-filled (0.5) where the code floor is not
        met so the EMA stays continuous (the fused CUDA kernel path —
        a NaN-bearing column would fall back to pandas)
      - mkt_thrust = the Zweig Breadth Thrust day: the EMA at/above
        0.615 while it sat below 0.40 BREADTH_THRUST_WITHIN sessions
        earlier (the from->to crossing inside the window)
      - mkt_9to1_up / mkt_9to1_dn = the 9:1 up/down days (adv >= 9x
        dec / dec >= 9x adv, both at the code floor); mkt_up_ratio /
        mkt_dn_ratio carry the day's ratio (floored at the 9:1 bar's
        side value when the denominator is 0) for the history record.

    The frame is tiny (one row per session); the engines join it per
    DATE onto every code's frame — the market day is identical context
    for all codes, each code's cell measures its own forward blend."""
    base = _FIRST_DATE_SOURCE[sec_type]
    # the same clean-row filter the family fetches admit
    ohl = {"index": "AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE",
           "etf": "AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE",
           "stock": "AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE"}
    # analysis/analysis_signals/fetch/inputs/_shared/market_breadth
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_shared/market_breadth",
        base_table=frag(base),
        ohl_filter=frag(ohl[sec_type]),
    )
    rows = await conn.fetch(view.sql)
    if not rows:
        return pd.DataFrame(columns=_BREADTH_COLUMNS)
    df = pd.DataFrame(
        [dict(r) for r in rows], columns=["date", "adv", "dec"],
    )
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    n = (df["adv"] + df["dec"]).astype("float64")
    ratio = (df["adv"] / n.where(n > 0)).where(
        n >= cfg.BREADTH_MIN_CODES,
    )
    # neutral-fill below the code floor (early sessions) — keeps the
    # EMA on the CUDA kernel path (NaN would fall back to pandas)
    ratio = ratio.fillna(0.5)
    work = pd.DataFrame(
        {"code": np.repeat("mkt", len(df)), "ratio": ratio},
        index=df.index,
    )
    work = compute_emas(work, "code", "ratio", [cfg.BREADTH_EMA_SPAN])
    ema = work[f"ema{cfg.BREADTH_EMA_SPAN}"]
    within = cfg.BREADTH_THRUST_WITHIN
    ema_prev = ema.shift(within)
    thrust = (ema >= cfg.BREADTH_THRUST_TO) \
        & (ema_prev < cfg.BREADTH_THRUST_FROM)
    dec_safe = df["dec"].where(df["dec"] > 0, 1)
    adv_safe = df["adv"].where(df["adv"] > 0, 1)
    up_ratio = (df["adv"] / dec_safe).where(n >= cfg.BREADTH_MIN_CODES)
    dn_ratio = (df["dec"] / adv_safe).where(n >= cfg.BREADTH_MIN_CODES)
    r9 = cfg.BREADTH_9TO1_RATIO
    out = pd.DataFrame(
        {
            "date": df["date"],
            "mkt_breadth_ema10": ema,
            "mkt_thrust": thrust.fillna(False),
            "mkt_9to1_up": (up_ratio >= r9).fillna(False),
            "mkt_9to1_dn": (dn_ratio >= r9).fillna(False),
            "mkt_up_ratio": up_ratio.fillna(r9),
            "mkt_dn_ratio": dn_ratio.fillna(r9),
        },
        index=df.index,
    )
    return out[_BREADTH_COLUMNS]


class ReplicaFallbackReadConn:
    """Thin asyncpg read-connection wrapper that mirrors
    ``_common.db_commons._router``'s one-time primary failover for
    long-lived pipeline ``read_conn`` sessions.

    The router's built-in retry wraps only its pooled ``execute_async``
    helper; pipelines holding a standalone replica ``asyncpg.Connection``
    would otherwise abort on a transient replica recovery conflict
    (SQLSTATE ``40001`` — the 2026-12-08 ``signals_monthly`` stock-child
    crashes). On any replica-unavailable SQLSTATE (``40001``, ``57014``,
    ``57P0x``, ``08xxx``) while on the replica, this wrapper busts the
    lag-probe cache, swaps its underlying connection to the primary for
    the remainder of the run, and retries the failed read once."""

    def __init__(self, conn, *, on_replica: bool) -> None:
        self._conn = conn
        self._on_replica = on_replica

    async def _run_with_failover(self, method: str, *args, **kwargs):
        from _common.db_commons import get_db_connection_async
        from _common.db_commons._router import (
            _bust_lag_cache,
            _is_replica_unavailable_error,
        )

        try:
            return await getattr(self._conn, method)(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 — narrowed by SQLSTATE check
            if not (self._on_replica and _is_replica_unavailable_error(exc)):
                raise
            _bust_lag_cache()
            logger.warning(
                "    [DB] replica read failed (%s); failing over read_conn "
                "to primary and retrying once", exc,
            )
            old_conn = self._conn
            self._conn = await get_db_connection_async()
            self._on_replica = False
            try:
                await old_conn.close()
            except Exception:  # noqa: BLE001 — close is best-effort
                pass
            return await getattr(self._conn, method)(*args, **kwargs)

    async def fetch(self, query: str, *args, **kwargs):
        return await self._run_with_failover("fetch", query, *args, **kwargs)

    async def fetchrow(self, query: str, *args, **kwargs):
        return await self._run_with_failover("fetchrow", query, *args, **kwargs)

    async def fetchval(self, query: str, *args, **kwargs):
        return await self._run_with_failover("fetchval", query, *args, **kwargs)

    async def execute(self, query: str, *args, **kwargs):
        return await self._run_with_failover("execute", query, *args, **kwargs)

    async def close(self) -> None:
        await self._conn.close()

    def terminate(self) -> None:
        self._conn.terminate()

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

