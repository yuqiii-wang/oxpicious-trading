"""Fetch layer for analysis.analysis_signals.valuation — the pipeline's source frames.

Equity: one fetch per (sec_type, valuation type) — the raw PE off
analysis.pe (type 0) and the PE ratio vs benchmark off analysis.pe_ratio
(type 3, 2026-12-07; IMPORTED verbatim — the ratio is the pe_and_dividends
pe stage's product, never re-derived here; a ratio row needs the
benchmark leg too, so the series carries the benchmark's weekly cadence),
and the equity-bond premium's source off the INNER JOIN of analysis.pe
with the risk-free leg (type 4, 2026-12-07 — config ERP_TREASURY_COL =
stats.debt_treasury's cb_10y, the debt-analytics equity-premium step's
benchmark column; a row exists where both legs publish).
Debt: the shared analysis.debt_analytics fetchers (treasury curve, credit
curve yields, 7D OMO observations) PLUS this package's credit-spreads
fetch reading stats.debt_credit_curve.spread_pct — the spread-to-
treasury metric must match builds.bond exactly, so it is read from the
source column, never recomputed from tenor columns — and the reverse
premium's equity leg (the benchmark code's PE by date, config
ERP_EQUITY_BENCHMARK_CODE = the SSE Composite 000001).

The EVALUATION frames (analysis_signals.valuation_performance's targets) read
the just-written substrate back PLUS the UNDERLYING movement curves
(2026-12-07, user-directed "add another dim for underlying curve not pe
no benchmark the curve 1,2,3,5 year highs and lows"): the levels fetch
is the curve target (the rule's own curve); the underlying fetch per
scope is the security's movement curve with no benchmark — the raw
close level (index / the industry composite), the chain of the
source-published daily changes (etf / stock, compounded HERE — the
chain's base is arbitrary and never stored), or the series' raw yield
(debt, x100 to bp, from the same yield-observation registry the debt
step ships with).

Class-first: one fetcher class owning the lag-gated read connection.
Dates carry the epoch-float8 DB-read convention, converted at the frame
boundary via epoch_col_to_dt64 (datetime64[us], cudf-clean)."""
from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64, host_array
from _common.labels import CODE_MAPS, SEC_TYPE_CODE
from _common.sql_views import frag, render_sql_view
from analysis.debt_analytics.config import CONFIG as DEBT_CONFIG
from analysis.debt_analytics.fetch import DebtSources
from analysis.debt_analytics.steps.roof_floor import (
    build_yield_observation_frame,
)

from analysis.analysis_signals.valuation import config

_VIEW_ROOT = "analysis/analysis_signals/valuation/fetch/"
_EVAL_VIEW_ROOT = "analysis/analysis_signals/valuation/evaluation/"

# Re-export the debt fetcher type for type annotations: the debt sources
# are the debt-analytics ones (same connection, same config object).
DebtFetcher = DebtSources

#: The evaluation frame's columns — the curve's own level (the curve
#: target) and its rank.
EVAL_COLUMNS = ["code", "date", "value", "pct_rank"]

#: The underlying movement frame's columns (the evaluation's second
#: target, target 1 'underlying').
UNDERLYING_COLUMNS = ["code", "date", "underlying"]

#: The underlying fetch view per EQUITY sec_type — index / industry read
#: their raw levels (close / the rebased composite mean_close); etf /
#: stock read the source-published daily change (pct), compounded into
#: the movement chain here.
_UNDERLYING_VIEWS = {
    "index": "underlying_index",
    "industry": "underlying_industry",
    "etf": "underlying_etf",
    "stock": "underlying_stock",
}


class ValuationSources:
    """The equity-side source readers + the debt sources holder.
    Constructed with the run's lag-gated read connection — every fetch
    is a SRC read (analysis.pe / stats.debt_* are other pipelines'
    tables this run never writes)."""

    def __init__(self, read_conn) -> None:
        self.read_conn = read_conn
        self.debt = DebtSources(read_conn, DEBT_CONFIG)

    # -- equity -----------------------------------------------------------

    async def fetch_pe(self, sec_type_code: int,
                       codes: Sequence[str]) -> pd.DataFrame:
        """The scope's raw PE — [code, date, pe], one row per published
        positive PE (analysis.pe, the sec_type's rows). ``codes`` is the
        run's PASSED scope (``_common.code_scope.CodeScope`` — the full
        universe on the nightly / dev run). Full history per run: the
        rank kernel needs each code's whole trailing context."""
        return await self._frame(
            _VIEW_ROOT + "pe", ["code", "date", "pe"],
            sec_type=sec_type_code, codes=list(codes))

    async def fetch_pe_ratio(self, sec_type_code: int,
                             codes: Sequence[str]) -> pd.DataFrame:
        """The scope's PE ratio vs the SSE Composite benchmark —
        [code, date, pe_ratio], one row per analysis.pe_ratio row (the
        pe_and_dividends pe stage's product, imported verbatim — a row
        needs the benchmark leg's PE too, so the series carries the
        benchmark's weekly cadence gaps). ``codes`` is the run's PASSED
        scope; full history per run (the rank kernel's trailing
        context)."""
        return await self._frame(
            _VIEW_ROOT + "pe_ratio", ["code", "date", "pe_ratio"],
            sec_type=sec_type_code, codes=list(codes))

    async def fetch_pe_universe(self, sec_type_code: int) -> list[str]:
        """The sec_type's data-defined universe — every analysis.pe code
        (the INDUSTRY resolver: industry has no CodeScope base-stats
        table, so the pipeline's admission is its own source)."""
        rendered = render_sql_view(_VIEW_ROOT + "pe_universe",
                                   sec_type=sec_type_code)
        rows = await self.read_conn.fetch(rendered.sql, *rendered.params)
        return sorted(r["code"] for r in rows)

    async def fetch_equity_premium(self, sec_type_code: int,
                                   codes: Sequence[str]) -> pd.DataFrame:
        """The scope's equity-bond premium SOURCE — the inner join of
        analysis.pe with the risk-free leg (config ERP_TREASURY_COL, the
        debt-analytics equity-premium step's benchmark column of
        stats.debt_treasury): [code, date, pe, <benchmark>], one row per
        date BOTH legs publish (the join IS the metric's admission — the
        treasury leg gates the curve's start, like pe_ratio's benchmark
        leg). ``codes`` is the run's PASSED scope; full history per run
        (the rank kernel needs each code's whole trailing context)."""
        bench = config.ERP_TREASURY_COL
        return await self._frame(
            _VIEW_ROOT + "equity_premium",
            ["code", "date", "pe", bench],
            sec_type=sec_type_code, codes=list(codes),
            benchmark=frag(bench))

    async def fetch_equity_benchmark_pe(self) -> pd.DataFrame:
        """The DEBT-side reverse premium's equity leg — the benchmark
        code's PE by date (analysis.pe, sec_type index; config
        ERP_EQUITY_BENCHMARK_CODE = the SSE Composite 000001, the
        pe_ratio stage's benchmark): [date, pe], full history. The debt
        step merges it onto the yield registry by date (inner)."""
        return await self._frame(
            _VIEW_ROOT + "equity_benchmark_pe", ["date", "pe"],
            sec_type=SEC_TYPE_CODE["index"],
            code=config.ERP_EQUITY_BENCHMARK_CODE)

    async def fetch_evaluation_levels(
            self, sec_type_code: int, type_code: int,
            codes: Sequence[str] | None, *,
            conn=None) -> pd.DataFrame:
        """The evaluation's CURVE-target frame — the scope's valuation
        level rows of one valuation type, EVAL_COLUMNS-ordered (the
        rule's own curve is the primary target). ``codes`` None or empty
        = every series of the sec_type (the 'all' universe). Full
        history per run: every month end of the curve is a forecast run
        and each run needs its whole forward window. READ-AFTER-WRITE:
        the frame is ``analysis.valuation`` — the table THIS run's
        substrate stage just wrote — so the caller passes its WRITE
        connection; a replica-routed read here can miss the rows the
        run itself landed seconds earlier (the 2026-12-08 monthly
        force's first eval scope saw an empty frame and wrote no runs
        for a scope it had just purged)."""
        return await self._frame(
            _EVAL_VIEW_ROOT + "levels", EVAL_COLUMNS,
            codes=list(codes or []), sec_type=sec_type_code,
            valuation_type=type_code, conn=conn)

    async def fetch_underlying_levels(
            self, sec_type: str,
            codes: Sequence[str] | None) -> pd.DataFrame:
        """The evaluation's UNDERLYING-target frame for one equity
        sec_type — UNDERLYING_COLUMNS-ordered, full history per code.

        index / industry: the raw level (close / the rebased composite
        mean_close) verbatim. etf / stock: the source-published daily
        change (pct_change) compounded into the movement chain —
        exp(cumsum(ln(1 + pct/100))) per code, the base 1.0 at the
        code's first row (arbitrary, never stored; a null daily change
        rides as 0 — no trading, no movement). One whole-frame grouped
        pass, cudf-native end to end (log1p / grouped cumsum / exp)."""
        view = _UNDERLYING_VIEWS[sec_type]
        args = {"codes": list(codes or [])}
        if sec_type in ("etf", "stock"):
            frame = await self._frame(_EVAL_VIEW_ROOT + view,
                                      ["code", "date", "pct"], **args)
            if frame.empty:
                return pd.DataFrame(columns=UNDERLYING_COLUMNS)
            frame = frame.sort_values(["code", "date"]).reset_index(drop=True)
            step = np.log1p(frame["pct"].fillna(0.0) / 100.0)
            chain = np.exp(step.groupby(frame["code"]).cumsum())
            return pd.DataFrame({
                "code": frame["code"], "date": frame["date"],
                "underlying": chain,
            })
        frame = await self._frame(_EVAL_VIEW_ROOT + view,
                                  ["code", "date", "level"], **args)
        if frame.empty:
            return pd.DataFrame(columns=UNDERLYING_COLUMNS)
        frame = frame.rename(columns={"level": "underlying"})
        return frame[UNDERLYING_COLUMNS]

    async def fetch_debt_underlying(
            self, codes: Sequence[str] | None) -> pd.DataFrame:
        """The DEBT scope's UNDERLYING-target frame — every registry
        series' RAW yield (the curve each spread was offset from: the
        credit yield on the credit curves, the treasury yield on cgb),
        x100 so a bp change is the plain difference (the spread values
        ride in bp too). Built from the SAME yield-observation registry
        the debt step and the policy-bound step ship with
        (build_yield_observation_frame over the debt-analytics config —
        one source of the series identity), keyed '<curve>_<tenor>';
        ``codes`` None or empty = the whole registry."""
        curve, credit, _spreads, _omo = await self.fetch_debt_frames()
        if curve.empty and credit.empty:
            return pd.DataFrame(columns=UNDERLYING_COLUMNS)
        obs, keys = build_yield_observation_frame(DEBT_CONFIG, curve, credit)
        if obs.empty or not keys:
            return pd.DataFrame(columns=UNDERLYING_COLUMNS)
        tenor_label = CODE_MAPS["bond_tenor"]
        # EVERYTHING on the proxied path (the obs frame is proxied): a
        # proxied-proxied merge runs on the GPU, and the OUTPUT stays
        # proxied too — the step joins it onto the proxied levels grid
        # (either side REAL would be the banned hybrid: cudf's
        # `right must be a Series or DataFrame` TypeError fallback)
        lookup = pd.DataFrame({
            "series_code": np.arange(len(keys), dtype=np.int64),
            "code": np.asarray([f"{c}_{tenor_label[int(t)]}" for c, t in keys],
                               dtype=object),
        })
        merged = obs.merge(lookup, on="series_code", how="inner")
        if codes:
            merged = merged[merged["code"].isin(list(codes))]
        if merged.empty:
            return pd.DataFrame(columns=UNDERLYING_COLUMNS)
        return pd.DataFrame({
            "code": np.asarray(host_array(
                merged["code"].to_numpy()), dtype=object),
            "date": host_array(merged["date"].to_numpy()),
            "underlying": host_array(
                merged["value"].to_numpy(dtype=np.float64,
                                         na_value=np.nan)) * 100.0,
        })[UNDERLYING_COLUMNS]

    # -- debt --------------------------------------------------------------

    async def fetch_debt_frames(self) -> tuple[pd.DataFrame, pd.DataFrame,
                                               pd.DataFrame, pd.DataFrame]:
        """The debt sources in one call — (curve wide, credit yields
        long, credit spreads long, omo observations). The first three
        ride the debt-analytics fetchers verbatim (same registry the
        policy-bound step builds from); the spreads fetch is this
        package's (stats.debt_credit_curve.spread_pct)."""
        curve = await self.debt.fetch_treasury_curve()
        credit = await self.debt.fetch_credit_curves()
        spreads = await self._frame(
            _VIEW_ROOT + "credit_spreads", ["curve", "date", "tenor", "spread_pct"])
        omo_7d = await self.debt.fetch_omo_7d_rate()
        return curve, credit, spreads, omo_7d

    # -- shared --------------------------------------------------------------

    async def _frame(self, view: str, columns: list[str],
                     *, conn=None, **args) -> pd.DataFrame:
        """Render one fetch template (its full loader path), run it,
        build the frame in ``columns`` order (the epoch date column
        converted in place). ``conn`` overrides the lag-gated replica
        read for a READ-AFTER-WRITE fetch (the caller read a table this
        same run just wrote)."""
        rendered = render_sql_view(view, **args)
        rows = await (conn or self.read_conn).fetch(
            rendered.sql, *rendered.params)
        if not rows:
            return pd.DataFrame(columns=columns)
        cols = rec_cols(rows)
        if "date_epoch" in cols:
            cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return pd.DataFrame(cols, columns=columns)
