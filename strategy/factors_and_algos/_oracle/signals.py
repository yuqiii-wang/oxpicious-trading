"""THE ORACLE'S SIGNALS — the pickup of ``analysis.oracle_signals``.

THE ORACLE'S ISOLATED MODULE SET (2026-12-14, user-directed: "the
oracle signal training model config in strategy singleton is totally
diff ... in implementation of oracle model config and training ...,
need to explicitly isolate the signals and model config and training
optimization in implementation as diff module to ensure no
intervention"). Three modules, each owning ONE concern — none imports
the Singleton's kernel machinery (``_kernel``), and none of it is
imported by that machinery:

    ``signals.py``  [1] THE SIGNALS — this module: what the oracle's
                    events ARE and where they come from
    ``config.py``   [2] THE MODEL CONFIG — how a pivot's stored grade
                    becomes the replayed confidence
    ``train/``      [3] THE TRAINING OPTIMIZATION — the exhaustive
                    search over the model config, on the static signal
                    stream

WHY THE ORACLE IS A DIFFERENT KIND OF MODEL (the user's point): a
signal-family portfolio LEARNS — its convolution kernels are trained
over blended families. The oracle's inputs are STATIC and known a
priori: its signals are picked up here, never computed — the hindsight
local-min / local-max pivots the analysis tier places
(``analysis.oracle_signals``) — and each pivot's confidence is the
analysis tier's own STORED grade. Nothing in this package re-decides a
pivot, re-places one or re-grades one; the pivot math and the grading
live in ``analysis.oracle_signals.engine`` and run after the families
in the daily pipeline (its evidence reads their history_signals).

THE CONFIDENCE IS GAP-PROPORTIONAL (the analysis tier's favorable-move
grade): each placed pivot is graded 0..100 by its favorable excursion
on EITHER side — a BUY by the biggest RISE within the next 20 traded
rows OR the biggest DROP within the 20 rows before it, a SELL by the
biggest drop after / the biggest rise before. Each leg grades on its
own LINEAR ramp from the 2% no-action floor to the 10% full bar, and
the pivot's grade is ``0.3 x pre-action leg + 0.7 x forward leg``. So
a pivot's confidence grows with the GAP between the pivot and the
neighbouring extremes — the previous window's and the next window's
(the bigger the move into and out of the pivot, the higher the grade);
both legs under the floor and the pivot emits nothing at all. A NULL
grade is an unrealized frontier window (< 20 future rows at the
frontier) — unknown is not small; the daily incremental re-grades it
as the forward window realizes.

LAYOUT per cudf-dtypes: the fetch is ONE read per run — OHLC LEFT
JOINed with the pivot rows on (code, date), materialized through the
REAL DataFrame ctor (``rows_to_df``); non-pivot bars carry NULL
``oracle_*`` columns. :meth:`OracleSignalSource.sides` /
:meth:`OracleSignalSource.swing` are whole-frame where-chains (no
per-group loops, no per-row state) over the frame the fetch handed in.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.labels import ORACLE_ACTION_CODE, SEC_TYPE_CODE
from _common.sql_views import frag, render_sql_view
from strategy._common.debt_series import DebtSeriesLoader
from strategy.factors_and_algos._algo.fetch_base import (
    basic_stats_table,
    rows_to_df,
)
from _common.df_utils import safe_columns

__all__ = ["OracleSignalSource"]

#: The pickup's source — the analysis tier's hindsight pivot table. It
#: is the strategy side's ONLY oracle input: read here, never written.
SOURCE_TABLE = "analysis.oracle_signals"


class OracleSignalSource:
    """THE ORACLE'S SIGNALS — fetch and read the pivot stream.

    Stateless (a plain class, no per-run state): ``fetch`` is the ONE
    read a run (or a study) makes, and the two readers map a fetched
    frame onto the event sides and the swing evidence. Signing a pivot
    and sizing its confidence is NOT here — that is the model config's
    job (``config.OracleModelConfig``).
    """

    SOURCE_TABLE = SOURCE_TABLE

    #: Event columns the fetch carries (NULL on non-pivot bars). The
    #: swing-target DATE stays out of the frame (the reason phrasing
    #: needs only its price — a date column in rows_to_df's numeric
    #: conversion renders nan).
    EVENT_COLUMNS: tuple = (
        "oracle_action",       # static.label_dim 'oracle_action' code
        "oracle_window_days",  # the pivot order (5)
        "oracle_ext_price",    # the swing-target close (NULL at frontier)
        "oracle_confidence",   # the favorable-move grade 0..100
                               # (NULL = a backward-dust unrealized
                               # frontier window)
    )

    # ------------------------------------------------------------------
    # Fetch — OHLC + the oracle's pivot rows
    # ------------------------------------------------------------------
    async def fetch(
        self, conn, sec_type: str, codes: list,
    ) -> pd.DataFrame:
        """Fetch OHLC LEFT JOINed with the oracle's pivot actions.

        ``analysis.oracle_signals`` (PK ``(sec_type, code, date)`` —
        one pivot row per date by construction, no DISTINCT ON needed)
        against the full OHLC series — fill prices + daily rows need
        every bar. Non-pivot bars carry NULL ``oracle_*`` columns.
        """
        if not codes:
            return pd.DataFrame()
        if sec_type == "debt":
            return await self._fetch_debt(conn, sec_type, codes)
        view = render_sql_view(
            "strategy/oracle/signals",
            sec_type=sec_type,
            codes=sorted(codes),
            sec_code=SEC_TYPE_CODE[sec_type],
            bars_table=frag(basic_stats_table(sec_type)),
        )
        rows = await conn.fetch(view.sql, *view.params)
        numeric_cols = [
            "open_price", "high_price", "low_price", "close_price",
            *self.EVENT_COLUMNS,
        ]
        return rows_to_df(rows, numeric_cols)

    async def _fetch_debt(self, conn, sec_type: str, codes: list) -> pd.DataFrame:
        """The debt scope: OHLC from the constant-duration debt series,
        the pivots from the debt view (keyed ``<curve>_<tenor>``)."""
        ohlc = await DebtSeriesLoader(conn).fetch_ohlc_df(codes)
        if ohlc.empty:
            return ohlc
        view = render_sql_view(
            "strategy/debt/oracle_signals",
            sec_type_code=SEC_TYPE_CODE["debt"],
            codes=sorted(codes),
        )
        o_rows = await conn.fetch(view.sql, *view.params)
        if not o_rows:
            out = ohlc.copy()
            for col in self.EVENT_COLUMNS:
                out[col] = np.nan
            return out
        o_df = rows_to_df(o_rows, list(self.EVENT_COLUMNS))
        merged = ohlc.merge(o_df, on=["code", "date"], how="left")
        return merged.sort_values(["code", "date"]).reset_index(drop=True)

    # ------------------------------------------------------------------
    # Read — the event sides and the swing evidence
    # ------------------------------------------------------------------
    @staticmethod
    def sides(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        """The pure boolean event masks ``(is_buy, is_sell)`` — a local
        min takes a BUY, a local max a SELL (a bar is never both)."""
        is_buy = df["oracle_action"] == ORACLE_ACTION_CODE["buy"]
        is_sell = df["oracle_action"] == ORACLE_ACTION_CODE["sell"]
        return is_buy, is_sell

    @staticmethod
    def swing(df: pd.DataFrame, is_buy: pd.Series) -> pd.Series:
        """The ext-based swing per row, side-aligned — the evidence the
        grade was scaled from (a percent fraction). NaN where the swing
        is unknown (the frontier). Debt stores positive yields in
        ``oracle_ext_price`` (polarity flipped via 1/y): BUY at a yield
        high profits when the yield falls to ext_price; SELL at a yield
        low avoids a yield rise to ext_price."""
        ext = df["oracle_ext_price"]
        if "yield_pct" in safe_columns(df):
            yld = df["yield_pct"]
            swing = 1.0 - ext / yld
            swing = swing.where(is_buy, ext / yld - 1.0)
        else:
            close = df["close_price"]
            swing = ext / close - 1.0        # buy: the rise to the next max
            swing = swing.where(is_buy, 1.0 - ext / close)  # sell: the fall
        return swing
