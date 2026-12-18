"""Fetch layer for analysis.analysis_signals.risks — the pipeline's
source frames.

Margin balance (risk_type 0 = margin) from the margins analytics —
the PURE curve plus the member-change flag (2026-12-12, user-directed
"use ema6 margin rather than pure margin": the step folds the EMA6 —
the Margin Trends page's ema6 construction, stable rows only):
  industry analysis.margin_industry_stats' per-member-NORMALIZED
           STOCK balance (the stock *_norm side alone; 2026-12-12
           user-directed "for industry, let use stock margin, not
           etf" — the industry curve reads its stock margin members
           only, the ETF side stays out);
           NULL (NaN) on a null normalized stock day, with
           ``member_changed`` int 0/1 flagging the STOCK side's member
           count differing from the previous date's
  exchange analysis.exchange_margin_summary's OFFICIAL market-wide
           rz_balance total (2026-12-12, user-directed "for analysis
           signals risk margin, only industry and exchange are
           included, remove other scopes" — the venue-published 汇总
           that covers securities absent from the public detail
           export); NULL (NaN) on a null-curve day, and
           ``member_changed`` always 0 — the venue totals carry no
           contributing-membership, so the step's stable filter is the
           non-null curve alone (the Margin Trends exchange
           attribution's walk)

Roof/Floor Gaps closes (risk_type 1 = roof_floor_gap, 2026-12-12): the
ma-spread roof/floor anchor table's per-(code, date) closes at each
rule's OWN period (config.POSITION_RULES / config.SLOPE_RULES) —
analysis.mov_ave_spreads_roof_and_floor_lines, the table the MA-Spread
page's Roof/Floor Gaps section derives its gap lines from (the etf /
index / stock scopes and — user-directed "update for industry as
well" — the industry composite scope).

The EVALUATION frames (analysis_signals.risk_performance's targets):
  target 0 curve       levels read back from analysis_signals.risk
                       (READ-AFTER-WRITE — pass the WRITE connection).
  target 1 underlying  REUSED VERBATIM from ValuationSources
                       (analysis.analysis_signals.valuation.fetch.
                       ValuationSources.fetch_underlying_levels): the
                       raw close / industry composite / split-robust
                       daily-change chain are scope-generic already.

Class-first: one fetcher class owning the lag-gated read connection.
Dates carry the epoch-float8 DB-read convention, converted at the frame
boundary via epoch_col_to_dt64 (datetime64[us], cudf-clean)."""
from __future__ import annotations

from typing import Sequence

import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import frag, render_sql_view
from analysis.analysis_signals.risks import config
from analysis.analysis_signals.valuation.fetch import (
    EVAL_COLUMNS,
    ValuationSources,
)

_VIEW_ROOT = "analysis/analysis_signals/risks/fetch/"
_EVAL_VIEW_ROOT = "analysis/analysis_signals/risks/evaluation/"

#: Per-sec_type margin balance fetch view under _VIEW_ROOT.
_MARGIN_VIEWS: dict[str, str] = {
    "industry": "margin_industry",
    "exchange": "margin_exchange",
}

#: The TREND risk type's close table per sec_type — the base-stats table
#: the trend classification rides (a SQL FRAGMENT arg of the
#: trend_monotone_source view; analysis.trend_days classifies exactly
#: these scopes).
_CLOSE_TABLES: dict[str, str] = {
    "index": "stats.index_basic_stats",
    "etf": "stats.etf_basic_stats",
    "stock": "stats.stock_basic_stats",
}


class RiskSources:
    """The risk source readers. Constructed with the run's lag-gated
    read connection — every source fetch is a SRC read off tables this
    run never writes. Delegates underlying price movement fetches to
    ValuationSources (single source of truth)."""

    def __init__(self, read_conn) -> None:
        self.read_conn = read_conn
        self._valuation = ValuationSources(read_conn)

    async def fetch_margin(self, sec_type: str,
                           codes: Sequence[str]) -> pd.DataFrame:
        """The scope's margin financing balance — [code, date,
        margin_balance, member_changed], one row per date
        (``margin_balance`` NaN on a null-curve day). Full history per
        run: the EMA6 recursion and the rank kernel each need each
        code's whole trailing context."""
        view = _MARGIN_VIEWS[sec_type]
        return await self._frame(
            _VIEW_ROOT + view,
            ["code", "date", "margin_balance", "member_changed"],
            codes=list(codes))

    async def fetch_roof_floor_gap(self, sec_type: str,
                                   codes: Sequence[str],
                                   window: int) -> pd.DataFrame:
        """The scope's roof/floor-lines source closes — [code, date,
        close], one row per trading date at the RULE'S OWN period
        (``window`` — each range-position rule its config.POSITION_RULES
        day range, each slope rule its config.SLOPE_RULES day range;
        ``today_close`` is identical across a date's period rows, the
        period filter just dedupes to one row per (code, date) via the
        PK prefix). Full history per run: the range window and the rank
        kernel each need the code's whole trailing context. The range
        steps compute the rolling gauge off these closes themselves —
        the table stores no whole-window extremes (the Gaps read
        derives them at read time too)."""
        return await self._frame(
            _VIEW_ROOT + "rf_gap_source",
            ["code", "date", "close"], codes=list(codes),
            sec_type=config.SEC_TYPE_CODES[sec_type],
            window=window)

    async def fetch_trend_monotone(self, sec_type: str,
                                   codes: Sequence[str]) -> pd.DataFrame:
        """The TREND risk type's (risk_type 2, 2026-12-16) source frame —
        [code, date, close, trend]: the scope's per-date closes joined to
        its analysis.trend_days classification (the step folds the
        direction legs' monotonicity off these; full history per code —
        the leg runs and the trailing rank kernel each need the code's
        whole trailing context). The close table is the sec_type's own
        base-stats table (a fragment arg — never a parameter value)."""
        close_table = frag(_CLOSE_TABLES[sec_type])
        return await self._frame(
            _VIEW_ROOT + "trend_monotone_source",
            ["code", "date", "close", "trend"], codes=list(codes),
            sec_type=config.SEC_TYPE_CODES[sec_type],
            close_table=close_table)

    async def fetch_industry_universe(self) -> list[str]:
        """The INDUSTRY scope's data-defined margin universe — every
        industry_id with at least one positive normalized stock+ETF
        balance row in analysis.margin_industry_stats (the fetch view's
        own admission)."""
        rendered = render_sql_view(_VIEW_ROOT + "margin_industry_universe")
        rows = await self.read_conn.fetch(rendered.sql, *rendered.params)
        return sorted(r["code"] for r in rows)

    async def fetch_exchange_universe(self) -> list[str]:
        """The EXCHANGE scope's data-defined universe — every venue
        code with at least one usable rz_balance row in
        analysis.exchange_margin_summary ('SS' / 'SZ'; the scope word
        reads as this universe, never a stored list)."""
        rendered = render_sql_view(_VIEW_ROOT + "margin_exchange_universe")
        rows = await self.read_conn.fetch(rendered.sql, *rendered.params)
        return sorted(r["code"] for r in rows)

    async def fetch_roof_floor_gap_industry_universe(self) -> list[str]:
        """The INDUSTRY scope's data-defined roof_floor_gap universe —
        every industry_id the ma-spread roof/floor lines table covers at
        sec_type 3 (the pipeline's admission is its own source, the
        margin_industry_universe precedent). The industry scope carries
        BOTH types since 2026-12-12 (user-directed "update for industry
        as well"), so the run's industry code list is the UNION of this
        and the margin universe — each type's own fetch + missing-key
        probe narrows to its own carriers naturally."""
        rendered = render_sql_view(
            _VIEW_ROOT + "rf_gap_industry_universe")
        rows = await self.read_conn.fetch(rendered.sql, *rendered.params)
        return sorted(r["code"] for r in rows)

    async def fetch_evaluation_levels(
            self, sec_type_code: int, type_code: int, sub_type_code: int,
            codes: Sequence[str] | None, *,
            conn=None) -> pd.DataFrame:
        """The evaluation's CURVE-target frame — the scope's risk level
        rows of ONE RULE (risk type + sub type — the curve grain IS the
        rule grain), EVAL_COLUMNS-ordered. READ-AFTER-WRITE: pass the
        WRITE connection so rows landed seconds earlier are never
        missed behind replica lag."""
        return await self._frame(
            _EVAL_VIEW_ROOT + "levels", EVAL_COLUMNS,
            codes=list(codes or []), sec_type=sec_type_code,
            risk_type=type_code, risk_sub_type=sub_type_code, conn=conn)

    async def fetch_underlying_levels(
            self, sec_type: str,
            codes: Sequence[str] | None) -> pd.DataFrame:
        """The evaluation's UNDERLYING-target frame — reused verbatim
        from ValuationSources (raw close / industry composite mean_close
        / etf·stock split-robust daily-change chain)."""
        return await self._valuation.fetch_underlying_levels(sec_type, codes)

    async def _frame(self, view: str, columns: list[str],
                     *, conn=None, **args) -> pd.DataFrame:
        rendered = render_sql_view(view, **args)
        rows = await (conn or self.read_conn).fetch(
            rendered.sql, *rendered.params)
        if not rows:
            return pd.DataFrame(columns=columns)
        cols = rec_cols(rows)
        if "date_epoch" in cols:
            cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return pd.DataFrame(cols, columns=columns)
