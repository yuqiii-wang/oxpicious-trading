"""The kernel comb's SOURCE fetch — the valuation and risk curves.

The valuation and risk today kernels read one curve each off the
Signals Valuation / Risks pages' substrates
(:mod:`strategy.factors_and_algos._kernel.sources` decides WHICH):
``analysis_signals.valuation`` and ``analysis_signals.risk``, as their
own-history trailing percentile rank. The SQL lives in the view files
``strategy/kernel/valuation_rank`` and ``strategy/kernel/risk_rank``
(scope-bound on the primary keys — never a scan).

A curve publishes on its own cadence (the PE daily, the weekly-cadenced
types on the benchmark's dates), so a bar between two publications
carries the LAST PUBLISHED reading forward — an as-of join, causal by
construction (never a backfill). A reading carried longer than
:data:`~strategy.factors_and_algos._kernel.data_definitions.STALE_BARS`
bars reads NEUTRAL: a curve that stopped publishing is no evidence.

The collector calls :meth:`KernelSourceFetcher.fetch` once per fetched
batch and :meth:`KernelSourceFetcher.attach` on the unified frame (the
frame MUST be sorted by (code, date)).

cudf note: the attach is ONE whole-frame pass — a left merge on (code,
date), a per-code forward fill and a per-code cumcount. No per-group
loops, no host boundary.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd

from _common.df_utils import safe_columns
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import render_sql_view
from strategy.factors_and_algos._algo.fetch_base import rows_to_df
from strategy.factors_and_algos._kernel.data_definitions import STALE_BARS
from strategy.factors_and_algos._kernel.sources import KernelSources

#: The frame columns the source fetch carries: the as-of valuation rank
#: and the as-of risk rank (NaN = no reading at the bar).
VALUATION_RANK_COL: str = "kernel_val_rank"
RISK_RANK_COL: str = "kernel_risk_rank"
RANK_COLS: tuple = (VALUATION_RANK_COL, RISK_RANK_COL)

_VALUATION_VIEW = "strategy/kernel/valuation_rank"
_RISK_VIEW = "strategy/kernel/risk_rank"

_KEYS = ["code", "date"]


class KernelSourceFetcher:
    """Reads the two curves of a scope and carries them onto a frame.
    One instance per collector."""

    async def fetch(
        self,
        conn,
        sec_type: str,
        codes: Sequence[str],
        sources: KernelSources,
    ) -> pd.DataFrame:
        """``(code, date, kernel_val_rank, kernel_risk_rank)`` — one row
        per date either curve publishes for the scope (the other curve's
        rank NaN there). Empty when neither curve publishes."""
        if not codes:
            return pd.DataFrame()
        sec_code = SEC_TYPE_CODE[sec_type]
        scope = sorted(set(codes))

        valuation = render_sql_view(
            _VALUATION_VIEW, sec_type_code=sec_code,
            valuation_type=sources.valuation_type, codes=scope)
        ranks = rows_to_df(
            await conn.fetch(valuation.sql, *valuation.params),
            [VALUATION_RANK_COL])

        risk = render_sql_view(
            _RISK_VIEW, sec_type_code=sec_code,
            risk_type=sources.risk_type, risk_sub_type=sources.risk_sub_type,
            codes=scope)
        risk_ranks = rows_to_df(
            await conn.fetch(risk.sql, *risk.params), [RISK_RANK_COL])

        if ranks.empty:
            return risk_ranks
        if risk_ranks.empty:
            return ranks
        return ranks.merge(risk_ranks, on=_KEYS, how="outer")

    @staticmethod
    def attach(df: pd.DataFrame, ranks: pd.DataFrame) -> pd.DataFrame:
        """Left-merge the ranks onto the unified frame and carry each
        code's last published reading forward (stale beyond
        :data:`STALE_BARS` bars → NaN). Both rank columns always come
        out on the frame — NaN when a curve published nothing."""
        if ranks is not None and not ranks.empty and not df.empty:
            df = df.merge(ranks, on=_KEYS, how="left")
        columns = safe_columns(df)
        for col in RANK_COLS:
            if col not in columns:
                df[col] = np.nan
        if df.empty:
            return df
        # Row ordinal within the code: a reading's age is the ordinal
        # gap to its code's last publication at or before the row.
        order = df.groupby("code", sort=False).cumcount()
        grouped_code = df["code"]
        for col in RANK_COLS:
            published = df[col].notna()
            last_published = (
                order.where(published).groupby(grouped_code, sort=False).ffill())
            carried = df[col].groupby(grouped_code, sort=False).ffill()
            df[col] = carried.where(order - last_published <= STALE_BARS)
        return df


__all__ = [
    "RANK_COLS",
    "RISK_RANK_COL",
    "VALUATION_RANK_COL",
    "KernelSourceFetcher",
]
