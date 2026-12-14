"""Async DB fetchers for analysis.margins.industry_stocks.

Only the COMPOSITION-UNION membership and the scoped incremental history
fetch are new here — the margin history (full), the active-rongzi
universe and the recent-source-dates / ref-date probes are REUSED from
analysis.margins (fetch / pipeline) so both builds read the same sources
through the same admission rules.
"""
from __future__ import annotations

import datetime
from typing import Iterable, Set

import pandas as pd

from _common.sql_views import frag, render_sql_view


async def fetch_composition_membership(conn) -> pd.DataFrame:
    """Fetch the composition-union membership: DISTINCT
    (industry_id, industry_label, stock_code) over the stock compositions
    of every active classified index (the composition_membership sql view
    — the builds.industry member semantics minus the pool axis).

    Label conflicts (two member indices of one industry carrying
    different industry_label values — should not happen) are resolved
    host-side by compute_composition_industry_stats' per-industry label
    cache (first non-empty wins), exactly like builds.industry's
    aggregate_by_pool.

    Returns a DataFrame with columns: industry_id, industry_label,
    stock_code.

    Args:
        conn: asyncpg connection (lag-gated read route — SRC read).
    """
    view = render_sql_view(
        "analysis/margins/industry_stocks/fetch/composition_membership",
    )
    rows = await conn.fetch(view.sql, *view.params)
    return pd.DataFrame(
        {
            "industry_id": [r["industry_id"] for r in rows],
            "industry_label": [r["industry_label"] for r in rows],
            "stock_code": [r["stock_code"] for r in rows],
        }
    )


async def fetch_margin_history_by_dates_codes(
    conn,
    table: str,
    dates: Set[datetime.date],
    codes: Iterable[str],
) -> pd.DataFrame:
    """Fetch per-(code, date) rz_balance + rz_buy for the given codes,
    scoped to the given dates (the incremental widened window — targets
    ± INTERP_FETCH_EXPAND_DAYS so the positional interpolation has
    anchors; the compute is filtered back to the targets before the
    write).

    Same fetch shape as analysis.margins.fetch.fetch_margin_history (the
    two rongzi columns only — rongqin intentionally excluded per spec).

    Args:
        conn: asyncpg connection (lag-gated read route — SRC read).
        table: the margin source table (stats.stock_liquidity_margin).
        dates: the widened-window dates to fetch.
        codes: the composition-union member codes.
    """
    code_list = list(codes)
    date_list = sorted(dates)
    if not code_list or not date_list:
        return pd.DataFrame(
            columns=["code", "date", "rz_balance", "rz_buy"]
        )
    # margin_history_by_dates_codes view (src_table = the source table).
    view = render_sql_view(
        "analysis/margins/industry_stocks/fetch/margin_history_by_dates_codes",
        src_table=frag(table), dates=date_list, codes=code_list,
    )
    rows = await conn.fetch(view.sql, *view.params)
    return pd.DataFrame(
        {
            "code": [r["code"] for r in rows],
            "date": [r["date"] for r in rows],
            "rz_balance": [
                float(r["rz_balance"]) if r["rz_balance"] is not None else float("nan")
                for r in rows
            ],
            "rz_buy": [
                float(r["rz_buy"]) if r["rz_buy"] is not None else float("nan")
                for r in rows
            ],
        }
    )
