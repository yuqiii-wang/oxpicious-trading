"""The equity valuation steps (analysis.analysis_signals.valuation.steps.pe_valuation)
— each scope security's source level and its own-history trailing
percentile rank -> analysis_signals.valuation rows:

  PeValuationStep     — the raw PE (valuation type 0 pe) off
                        analysis.pe;
  PeRatioValuationStep — the PE ratio vs the SSE Composite benchmark
                        (valuation type 3 pe_ratio, 2026-12-07) off
                        analysis.pe_ratio — the ratio IMPORTED verbatim
                        (the pe_and_dividends pe stage's product, never
                        re-derived here; its series carries the
                        benchmark's weekly CSIndex cadence).
  EquityBondPremiumValuationStep — the equity-bond premium 股债性价比
                        (valuation type 4 equity_bond_premium,
                        2026-12-07): earnings yield (100 / PE) minus the
                        10Y ChinaBond treasury yield (the
                        debt-analytics equity-premium step's risk-free
                        leg) in bp — the equity scopes' third metric,
                        off the FETCH's inner join of analysis.pe with
                        stats.debt_treasury (a row exists where BOTH
                        legs publish).

ONE row per published source level: the level rule's curve is the
level itself, so a row exists wherever the level is defined. The
trailing rank is undefined inside the warm-up head (fewer than
``pe_min_obs`` observations) and stays NaN there — the write boundary
turns it into NULL.

Layout per cudf-dtypes: WHOLE-FRAME passes only — one sort_values + one
``grouped_rolling_rank_pct`` (the shared own-history rank kernel, the
mov_ave_spread ``{gap}_pct_rank`` semantics: 1.0 = the highest level the
code has seen inside the window, the current point included) + the
constant-code attach. No host core, no per-group loop, no row filter;
the frame stays the fetch's proxied frame end to end and materializes at
the write boundary (sanitize_for_db_insert in the entry point)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_rank_pct

from analysis.analysis_signals.valuation import config

_EMPTY_OUT = pd.DataFrame(columns=list(config.OUT_COLUMNS))


class PeValuationStep:
    """Computes one equity valuation type's rows for one sec_type's
    scope.

    ``source`` — the fetch frame [code, date, <source_col>] (full
    history per code; analysis.pe / analysis.pe_ratio only store
    strictly-positive levels so no NaN masking is needed).
    ``sec_type_code`` — the static.label_dim 'sec_type' code riding
    every output row. The source value column and the valuation_type
    stamp are CLASS attributes — the pe_ratio subclass overrides them
    and everything else (the rank windows, the whole-frame layout) is
    inherited unchanged.
    """

    #: the fetch frame's value column (verbatim into ``value``)
    source_col = "pe"
    #: the static.label_dim 'valuation_type' stamp
    type_code = config.TYPE_PE

    def __init__(self, cfg: config.ValuationConfig, source: pd.DataFrame,
                 sec_type_code: int) -> None:
        self.cfg = cfg
        self.source = source
        self.sec_type_code = sec_type_code

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered frame [sec_type, code, date,
        valuation_type, value, pct_rank] — one row per (code, date) the
        source publishes (pct_rank NaN inside the warm-up head)."""
        if self.source.empty:
            return _EMPTY_OUT.copy()
        df = self.source.sort_values(["code", "date"]).reset_index(drop=True)
        df["pct_rank"] = grouped_rolling_rank_pct(
            df, "code", self.source_col, self.cfg.pe_window,
            self.cfg.pe_min_obs)
        out = df[["code", "date"]].copy()
        out["value"] = df[self.source_col].astype("float64")
        out["pct_rank"] = df["pct_rank"].astype("float64")
        out["sec_type"] = np.int16(self.sec_type_code)
        out["valuation_type"] = np.int16(self.type_code)
        return out[list(config.OUT_COLUMNS)]


class PeRatioValuationStep(PeValuationStep):
    """The PE-ratio valuation rows (valuation type 3 pe_ratio): the
    security's PE ratio against the SSE Composite benchmark
    (analysis.pe_ratio) imported verbatim, ranked with the SAME equity
    trailing window as the raw PE (756 / 252 — the ratio's own history,
    never the benchmark's)."""

    source_col = "pe_ratio"
    type_code = config.TYPE_PE_RATIO


class EquityBondPremiumValuationStep(PeValuationStep):
    """The equity-bond premium valuation rows (valuation type 4
    equity_bond_premium, 股债性价比): the security's earnings yield (100 /
    PE) minus the 10Y ChinaBond treasury yield — the debt-analytics
    equity-premium step's metric (its risk-free leg, config
    ``erp_benchmark`` = stats.debt_treasury's cb_10y, imported as the
    config's ERP_TREASURY_COL), in basis points — ranked with the SAME
    equity trailing window (756 / 252, the window chosen to match
    erp_window so the two ERP readings stay comparable).

    The source frame is the FETCH's inner join [code, date, pe,
    <benchmark>] — a row exists where BOTH legs publish (the treasury
    leg gates the curve's start, like pe_ratio's benchmark leg). HIGH
    premium = equities cheap vs bonds; stored in bp so the curve reads
    with the page's other bp curves."""

    type_code = config.TYPE_EQUITY_BOND_PREMIUM

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered frame — one row per (code, date) both
        the PE and the benchmark yield publish (pct_rank NaN inside the
        warm-up head)."""
        if self.source.empty:
            return _EMPTY_OUT.copy()
        bench = self.cfg.debt.erp_benchmark
        df = self.source.sort_values(["code", "date"]).reset_index(drop=True)
        # a published PE is strictly positive (the source's own
        # admission) and the join's yield leg is NOT NULL by construction
        df["value"] = (100.0 / df["pe"] - df[bench]) * 100.0
        df["pct_rank"] = grouped_rolling_rank_pct(
            df, "code", "value", self.cfg.pe_window, self.cfg.pe_min_obs)
        out = df[["code", "date"]].copy()
        out["value"] = df["value"].astype("float64")
        out["pct_rank"] = df["pct_rank"].astype("float64")
        out["sec_type"] = np.int16(self.sec_type_code)
        out["valuation_type"] = np.int16(self.type_code)
        return out[list(config.OUT_COLUMNS)]
