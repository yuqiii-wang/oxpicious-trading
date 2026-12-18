"""The kernel comb's SOURCE fetch — the continuous dims' curves.

The valuation and risk continuous dims read their curves off the
Signals Valuation / Risks pages' substrates
(``analysis_signals.valuation`` and ``analysis_signals.risk``) as their
own-history trailing percentile rank; the registry names WHICH dim reads
WHICH curve (:mod:`strategy.factors_and_algos._kernel.sources`). Each
dim's rank rides the frame in its OWN column —
``kernel_rank_valuation_pe``, ``kernel_rank_risk_roof_floor_gap_slope_60d``
… — so a blend reads exactly the columns its live dims name. The SQL
lives in the view files ``strategy/kernel/valuation_rank`` and
``strategy/kernel/risk_rank`` (scope-bound on the primary keys — never a
scan); a MARKET-WIDE dim (``spec.market_wide`` set — one curve every
code of the scope reads by date) reads
``strategy/kernel/risk_rank_market`` instead: the storage address +
the run scope's codes joined in SQL, so the frame keeps the same
per-(code, date) shape and the attach machinery is unchanged.

A curve publishes on its own cadence (the PE daily, the weekly-cadenced
types on the benchmark's dates), so a bar between two publications
carries the LAST PUBLISHED reading forward — an as-of join, causal by
construction (never a backfill). A reading carried longer than
:data:`~strategy.factors_and_algos._kernel.data_definitions.STALE_BARS`
bars reads NEUTRAL: a curve that stopped publishing is no evidence.

The collector calls :meth:`KernelSourceFetcher.fetch` once per fetched
batch (one view render per curve dim) and :meth:`KernelSourceFetcher.attach`
on the unified frame (the frame MUST be sorted by (code, date)).

cudf note: the attach is ONE whole-frame pass — a left merge on (code,
date), a per-code forward fill and a per-code cumcount. No per-group
loops, no host boundary.
"""
from __future__ import annotations

from typing import Optional, Sequence

import pandas as pd

from _common.df_utils import safe_columns
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import render_sql_view
from strategy.factors_and_algos._algo.fetch_base import rows_to_df
from strategy.factors_and_algos._kernel.data_definitions import STALE_BARS
from strategy.factors_and_algos._kernel.sources import ContinuousDimSpec

_VALUATION_VIEW = "strategy/kernel/valuation_rank"
_RISK_VIEW = "strategy/kernel/risk_rank"
#: The MARKET-WIDE dim's view (spec.market_wide set): reads the curve at
#: its STORAGE address (sec_type + code — the same series for every
#: code of the scope) and joins the run scope's codes itself, so the
#: fetch keeps the per-(code, date) shape every other dim returns.
_RISK_MARKET_VIEW = "strategy/kernel/risk_rank_market"
#: The names the two views give their rank column (one per curve FAMILY)
#: — the fetch renames each curve's rank to its dim's own column.
_VALUATION_SQL_COL = "kernel_val_rank"
_RISK_SQL_COL = "kernel_risk_rank"

_KEYS = ["code", "date"]


class KernelSourceFetcher:
    """Reads the curve dims of a scope and carries them onto a frame.
    One instance per collector."""

    async def fetch(
        self,
        conn,
        sec_type: str,
        codes: Sequence[str],
        specs: Sequence[ContinuousDimSpec],
    ) -> pd.DataFrame:
        """``(code, date, <rank column>…)`` — one row per date any of the
        dims' curves publishes for the scope, each curve's rank in its own
        rank column (NaN where that curve has no row). Empty when no
        curve publishes. ``specs`` are the CURVE dims to read (a dim
        without a rank column — the position — is skipped)."""
        if not codes:
            return pd.DataFrame()
        sec_code = SEC_TYPE_CODE[sec_type]
        scope = sorted(set(codes))
        out: Optional[pd.DataFrame] = None
        for spec in specs:
            if spec.valuation_type is not None:
                view = render_sql_view(
                    _VALUATION_VIEW, sec_type_code=sec_code,
                    valuation_type=spec.valuation_type, codes=scope)
                sql_col = _VALUATION_SQL_COL
            elif spec.risk_type is not None and spec.risk_sub_type is not None:
                if spec.market_wide is not None:
                    # a MARKET-WIDE curve (the first of its kind:
                    # risk.margin.exchange_mean — the two exchanges' mean
                    # margin balance): the view reads the dim's STORAGE
                    # address (one series at the exchange scope's 'MEAN'
                    # code) and expands the run scope's codes over it, so
                    # every code carries the same market reading on the
                    # dates the curve publishes — the per-(code, date)
                    # shape every other dim returns, the merge / attach
                    # machinery unchanged (the per-code staleness
                    # forward-fill applies verbatim).
                    storage_sec, storage_code = spec.market_wide
                    view = render_sql_view(
                        _RISK_MARKET_VIEW,
                        sec_type_code=SEC_TYPE_CODE[storage_sec],
                        risk_type=spec.risk_type,
                        risk_sub_type=spec.risk_sub_type,
                        code=storage_code, codes=scope)
                else:
                    view = render_sql_view(
                        _RISK_VIEW, sec_type_code=sec_code,
                        risk_type=spec.risk_type,
                        risk_sub_type=spec.risk_sub_type, codes=scope)
                sql_col = _RISK_SQL_COL
            else:
                continue
            frame = rows_to_df(
                await conn.fetch(view.sql, *view.params), [sql_col])
            if frame.empty:
                continue
            # The view names its rank by family; on the frame the curve's
            # rank rides under the DIM's own column.
            frame = frame.rename(columns={sql_col: spec.rank_col})
            out = frame if out is None else out.merge(frame, on=_KEYS,
                                                      how="outer")
        return out if out is not None else pd.DataFrame()

    @staticmethod
    def attach(df: pd.DataFrame, ranks: pd.DataFrame,
               rank_cols: Sequence[str]) -> pd.DataFrame:
        """Left-merge the ranks onto the unified frame and carry each
        code's last published reading forward (stale beyond
        :data:`STALE_BARS` bars → NaN). A curve that published nothing
        leaves no column — a dim whose rank column is absent reads
        neutral."""
        if ranks is not None and not ranks.empty and not df.empty:
            df = df.merge(ranks, on=_KEYS, how="left")
        if df.empty:
            return df
        columns = safe_columns(df)
        present = [col for col in rank_cols if col in columns]
        if not present:
            return df
        # Row ordinal within the code: a reading's age is the ordinal
        # gap to its code's last publication at or before the row.
        order = df.groupby("code", sort=False).cumcount()
        grouped_code = df["code"]
        for col in present:
            published = df[col].notna()
            last_published = (
                order.where(published).groupby(grouped_code, sort=False).ffill())
            values = df[col].groupby(grouped_code, sort=False).ffill()
            df[col] = values.where(order - last_published <= STALE_BARS)
        return df


__all__ = ["KernelSourceFetcher"]
