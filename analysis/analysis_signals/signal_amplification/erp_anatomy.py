"""The ERP amplifier anatomy (analysis.analysis_signals.
signal_amplification.erp_anatomy).

ERP ANATOMY — the 'erp' parent type's per-day facts (2026-11-29,
user-directed "study if it could get used as signal amplification",
the equity side "only study about broad market index such as 沪深300"):
the EQUITY-BOND PREMIUM (股债性价比) of the broad-market SOURCE index —
``analysis.debt_equity_premium`` of config AMP_ERP_SOURCE_CODE (the
沪深300 flagship: erp = 100/PE − the 10Y CGB yield with its rolling
3-year z-score channel and expanding percentile, built nightly by
analysis.debt_analytics) — LEFT-joined per DATE onto the ohlcv anatomy
frame, plus the per-date derived axis the trend mask rides.

The premium is MARKET-level (one row per trading day, shared by every
code — a valuation STATE of the whole equity market versus bonds, the
NewsAnatomy precedent); the amplifiers AMPLIFY the existing families'
signals, they never create signals of their own.

  erp / erp_z / erp_std / erp_pct
                     the premium's stored columns verbatim (erp_z the
                     756-row z-score — HIGH = equities cheap vs bonds;
                     NULL through the channel's 250-observation warm-up)
  erp_ma            the premium's trailing AMP_ERP_TREND_WINDOW-row mean
                     (computed here on the market series BEFORE the
                     merge — the premium's own rows are the calendar)
  erp_gap_z         (erp − erp_ma) / erp_std — the premium's gap over its
                     trend mean in channel-sigma units (> 0 = cheapening
                     in progress: the price falling or yields falling)

THE STUDY (temp_scripts/erp_signal_vs_amplifier_study_2026-11-29.py —
the AmplificationEvidence convention on the 10 study indices): as a
stand-alone TRIGGER the premium has no edge at the 20-day horizon
(temp_scripts/hp_debt_erp_study_2026-11-29.py); as an AMPLIFIER of the
fired families' signals it does — the CHEAP regime (z >= +1.0) lifts the
BUY signals (rf_break +1.47pp t=4.75, mov_rsi +0.71pp t=3.30, momentum
+0.70pp t=3.07, crowdedness +0.98pp t=2.75), deepening with the z; the
premium above its 60-row mean lifts rf_break (+0.59pp) / bollinger
(+0.78pp) / mov_rsi — 6 of 6 years positive; the RICH regime (z <= -1.0)
lifts the momentum family's SELL only (+0.60pp t=4.75) and does NOT
discount buys (the dip-buying signals still work when equities are
expensive — the hypothesised BUY-discount measured flat).

Codes/dates without premium coverage keep NULL state columns — the
amplifier masks are NaN-safe and never fire there (an empty source
attaches all-NaN columns, the MarginAnatomy convention).

Layout: cudf GPU-first — one merge per DATE; the trend mean is one
rolling pass on the ~1.7k-row market series. Sec-types without a
premium (etf / stock — the source is an index) ride the same
market-level state: the premium describes the equity market, not the
code.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import render_sql_view

from analysis.analysis_signals import config as cfg

logger = logging.getLogger(__name__)

__all__ = ["ERP_ANATOMY_COLUMNS", "ErpAnatomy"]

# the fetched market-level columns (merged per DATE onto the anatomy
# frame; NULL where the premium has no row for the date)
_PANEL_COLUMNS = ["erp", "erp_z", "erp_std", "erp_pct"]

# the per-date derived axes (computed on the market series)
_DERIVED_COLUMNS = ["erp_ma", "erp_gap_z"]

# the anatomy columns this module contributes
ERP_ANATOMY_COLUMNS = _PANEL_COLUMNS + _DERIVED_COLUMNS

_VIEW = "analysis/analysis_signals/signal_amplification/erp_source"


class ErpAnatomy:
    """Fetch the broad-market source index's equity-bond premium,
    attach it per DATE onto the ohlcv anatomy frame, and compute the
    trend axis the erp_rising mask rides."""

    def __init__(self, conn) -> None:
        self.conn = conn

    # -- fetch ---------------------------------------------------------
    async def _fetch_source(self) -> pd.DataFrame:
        """The market-level premium panel — one row per trading day of
        the source index's premium history (full history; the trend
        mean needs it)."""
        view = render_sql_view(
            _VIEW, source_code=cfg.AMP_ERP_SOURCE_CODE)
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(columns=["date"] + _PANEL_COLUMNS)
        cols = rec_cols(rows)
        # the frame takes its columns from the VIEW's output names — a
        # view column that does not match the panel contract must fail
        # here, loudly, never become a silently empty (string-dtype)
        # column (the 2026-11-29 first force run: erp_z_756 vs erp_z)
        missing = [c for c in ["date", *_PANEL_COLUMNS] if c not in cols]
        if missing:
            raise ValueError(
                f"erp_source view is missing the panel columns {missing} "
                f"— its output names must match {_PANEL_COLUMNS}")
        df = pd.DataFrame(cols, columns=["date", *_PANEL_COLUMNS])
        # the DB-read convention: epoch float8 -> datetime64[us]
        df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
        return df

    # -- compute -------------------------------------------------------
    @staticmethod
    def compute(panel: pd.DataFrame) -> pd.DataFrame:
        """Add the per-date derived axes to the market panel (see the
        module docstring for the column semantics): the trailing mean
        and the sigma-normalised gap over it."""
        w = cfg.AMP_ERP_TREND_WINDOW
        panel["erp_ma"] = panel["erp"].rolling(w, min_periods=w).mean()
        std = panel["erp_std"]
        panel["erp_gap_z"] = ((panel["erp"] - panel["erp_ma"])
                              / std.where(std > 1e-12))
        return panel

    # -- attach --------------------------------------------------------
    async def attach(self, anatomy: pd.DataFrame) -> pd.DataFrame:
        """Fetch + merge the premium panel per DATE onto the ohlcv
        anatomy frame. An empty source attaches all-NaN state columns
        (the erp amplifiers go dormant — the MarginAnatomy
        convention)."""
        panel = await self._fetch_source()
        if panel.empty:
            logger.info("      erp anatomy: no premium rows for the "
                        f"source index {cfg.AMP_ERP_SOURCE_CODE} — erp "
                        "amplifiers dormant")
            for c in ERP_ANATOMY_COLUMNS:
                anatomy[c] = np.nan
            return anatomy
        panel = self.compute(panel)
        out = anatomy.merge(panel, on=["date"], how="left")
        logger.info(f"      erp anatomy: {len(panel):,} premium days of "
                    f"{cfg.AMP_ERP_SOURCE_CODE} merged onto {len(out):,} "
                    f"anatomy rows")
        return out
