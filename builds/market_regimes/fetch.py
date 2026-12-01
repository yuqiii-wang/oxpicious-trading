"""DB reads for builds.market_regimes — the per-(code, date) source fetch.

Loads each sec_type's price + trading_amount rows from the stats schema
(same price conventions as the forecast engines' fetch_analysis_inputs:
ETF adjusted close, estimated closes excluded) for the codes of the
active-universe pre-filter. The SELECTs render from
database/sql_views/builds/market_regimes/fetch/ at call time (one
template per sec_type, a `codes` array slot + a `lo` date-floor slot).

Two load shapes share :func:`fetch_regime_source`:

  - the FULL per-code history (``date_from`` unset) — what the wholesale
    run (``--force`` / ``--code``) and the incremental run's
    full-fetched codes read;
  - a warm-start WINDOW (``date_from`` = the window floor) — the
    incremental run's long-history codes: the trailing-moment legs only
    need the code's own recent rows (builds/market_regimes/incremental).
"""
from __future__ import annotations

import datetime
import logging
from collections.abc import Collection

import numpy as np
import pandas as pd

from _common._holidays_and_weekdays import recent_trading_day_cutoff
from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.labels import SEC_TYPE_CODE
from _common.pre_check_and_load import (
    RECENT_TRADING_DAYS,
    fetch_codes_with_recent_data_async,
)
from _common.sql_views import render_sql_view
from builds.market_regimes.config import (
    FULL_HISTORY_FROM,
    SEC_TYPE_IDENTITY_CODE_COLUMN,
    SEC_TYPE_IDENTITY_TABLE,
    SEC_TYPE_SOURCE_VIEW,
)

logger = logging.getLogger(__name__)

# Output columns of fetch_regime_source (the detector's inputs). sec_type
# rides the frame ONLY as its int16 frame code (the label-code contract);
# the TEXT string is re-materialized at the write boundary.
REGIME_SOURCE_COLUMNS = ("sec_type_id", "code", "date", "price",
                         "trading_amount")

# fetch_regime_source's sort order — the order compute_market_regimes and
# compute_regime_spans require.
SOURCE_KEYS = ["sec_type_id", "code", "date"]


def _empty_source() -> pd.DataFrame:
    return pd.DataFrame(columns=list(REGIME_SOURCE_COLUMNS))


async def fetch_active_codes(conn, sec_type: str) -> set[str]:
    """The sec_type's active universe: codes with at least one
    identity-table row in the last RECENT_TRADING_DAYS trading days
    (delisted / suspended codes are excluded — their regimes are stale by
    construction)."""
    cutoff = recent_trading_day_cutoff(RECENT_TRADING_DAYS)
    active = await fetch_codes_with_recent_data_async(
        conn, SEC_TYPE_IDENTITY_TABLE[sec_type], n_trading_days=RECENT_TRADING_DAYS,
        code_column=SEC_TYPE_IDENTITY_CODE_COLUMN[sec_type],
    )
    logger.info(
        f"      pre-filter: {len(active):,} {sec_type} codes have "
        f"data in the last {RECENT_TRADING_DAYS} trading days "
        f"(cutoff={cutoff.isoformat()})"
    )
    return set(active)


async def fetch_regime_source(
    conn,
    sec_type: str,
    *,
    code_filter: str | None = None,
    codes: Collection[str] | None = None,
    date_from: datetime.date | None = None,
) -> pd.DataFrame:
    """Fetch per-(code, date) price + amount rows for one sec_type.

    Which codes (first match wins):
      - ``code_filter`` (single-code mode): exactly that code — the
        active-universe pre-filter is bypassed;
      - ``codes``: exactly that collection (the incremental build's
        scope-detected code sets);
      - neither: the active universe (:func:`fetch_active_codes`).

    ``date_from`` bounds the load below (a python ``datetime.date``); unset
    = each code's FULL history.

    Returns a DataFrame with the REGIME_SOURCE_COLUMNS, sorted by
    (sec_type_id, code, date). Empty (with those columns) when the scope
    has no codes / no source rows.
    """
    if code_filter is not None:
        code_list = [code_filter]
    elif codes is not None:
        code_list = sorted(codes)
    else:
        active = await fetch_active_codes(conn, sec_type)
        code_list = sorted(active)
    if not code_list:
        return _empty_source()

    view = render_sql_view(
        SEC_TYPE_SOURCE_VIEW[sec_type],
        codes=code_list, lo=date_from or FULL_HISTORY_FROM,
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return _empty_source()

    # Positional record unpack + PRE-CTOR epoch conversion (the
    # crowdedness fetch idiom): passing asyncpg Records to the proxied
    # ctor logs "Cannot convert Record to a column" per fetch, so
    # rec_cols extracts whole columns host-side. The columns are mapped
    # to their frame names BY POSITION (the SELECT order code, date,
    # price, trading_amount) — never by the Record key: the industry
    # SELECT names its amount column total_trading_amount, and a
    # key-based `columns=` selection silently yields a null column for
    # it. The date column is converted while it is still a plain dict
    # entry and the frame comes out of the proxied ctor cudf-backed
    # from the start. NOT a REAL host frame with epoch_col_to_dt64's
    # (proxy) Series assigned in afterwards: that parks a GPU-backed
    # column inside a host frame and the sort below dies with
    # "AssertionError: DatetimeArray" (the 2026-11-26 fetch regression —
    # temp_scripts/probe_regime_fetch_ctor.py: 0 fallback lines this
    # way, 34 + the crash the other way).
    cols = dict(zip(REGIME_SOURCE_COLUMNS[1:], rec_cols(rows).values()))
    cols["date"] = epoch_col_to_dt64(cols["date"])
    df = pd.DataFrame(cols, columns=list(REGIME_SOURCE_COLUMNS[1:]))
    df.insert(0, "sec_type_id", np.int16(SEC_TYPE_CODE[sec_type]))
    return df.sort_values(SOURCE_KEYS).reset_index(drop=True)
