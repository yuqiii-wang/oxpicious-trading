"""Row contracts for the macro-analytics pipeline (class-first per
oxpicious-dev-conventions — pydantic carriers crossing module
boundaries; they never ride inside frame compute, materializing only at
the write boundary). Each model mirrors its table's DDL under
database/sql/analysis/; OUT_COLUMNS / OUT_NUMERIC_COLUMNS derive from
the field order so the frame->row contract stays single-sourced."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from analysis.macro_analytics import config

# The frame columns the write boundary does NOT treat as numbers
# (`end_date` is the market regime table's second DATE column).
_TEXT_AND_DATE_COLUMNS = ("code", "date", "end_date")


class MacroOvernightPassthroughRow(BaseModel):
    """One analysis.macro_overnight_passthrough row (grain: index x
    trading day with a real open) — the US / global overnight window
    against the index open gap / day / open→close log return, with the
    trailing (incl. the 5y cap window) / year-to-date pass-through
    correlations and the
    2s10s curve lead record. The overnight columns are NULL when the
    window holds no session of the driver; every statistic is NULL where
    undefined."""

    code: str
    date: object  # datetime.date at the write boundary

    close: float

    spx_overnight_pct: Optional[float] = None
    ixic_overnight_pct: Optional[float] = None
    dxy_overnight_pct: Optional[float] = None
    us10_overnight_bp: Optional[float] = None
    gc_overnight_pct: Optional[float] = None
    btc_overnight_pct: Optional[float] = None

    open_gap_pct: float
    ret_pct: float
    intraday_pct: float

    corr_gap_60: Optional[float] = None
    corr_gap_120: Optional[float] = None
    corr_gap_250: Optional[float] = None
    beta_gap_60: Optional[float] = None
    beta_gap_120: Optional[float] = None
    beta_gap_250: Optional[float] = None
    corr_close_60: Optional[float] = None
    corr_close_120: Optional[float] = None
    corr_close_250: Optional[float] = None
    corr_intraday_60: Optional[float] = None
    corr_intraday_120: Optional[float] = None
    corr_intraday_250: Optional[float] = None

    corr_gap_1260: Optional[float] = None
    beta_gap_1260: Optional[float] = None
    corr_close_1260: Optional[float] = None
    corr_intraday_1260: Optional[float] = None
    corr_close_ixic_1260: Optional[float] = None
    corr_close_dxy_1260: Optional[float] = None
    corr_close_us10_1260: Optional[float] = None
    corr_close_gc_1260: Optional[float] = None
    corr_close_btc_1260: Optional[float] = None

    ytd_corr_gap: Optional[float] = None
    ytd_corr_close: Optional[float] = None

    d2s10s_20d_bp: Optional[float] = None
    lead_corr_250: Optional[float] = None
    lead_corr_1260: Optional[float] = None


class MacroMarketRegimeRow(BaseModel):
    """One analysis.macro_market_regime row (grain: calendar half-year,
    keyed by its first trading day) — the cross-index medians of the
    within-period pass-through correlations, the rates pass-through and
    the US / global co-movements of the period."""

    date: object  # datetime.date at the write boundary
    end_date: object  # datetime.date at the write boundary

    n_codes: int
    n_sessions: int

    spx_corr_gap_median: Optional[float] = None
    spx_corr_close_median: Optional[float] = None
    spx_corr_intraday_median: Optional[float] = None
    spx_corr_close_share_pos: Optional[float] = None
    spx_beta_gap_median: Optional[float] = None
    ixic_corr_close_median: Optional[float] = None
    dxy_corr_close_median: Optional[float] = None
    us10_corr_close_median: Optional[float] = None
    btc_corr_close_median: Optional[float] = None

    us10_to_cn10_corr: Optional[float] = None
    us10_to_cn10_beta: Optional[float] = None
    cn_seesaw_corr_median: Optional[float] = None
    cn_vol_median_pct: Optional[float] = None

    us_spx_us10y_corr: Optional[float] = None
    gc_us10y_corr: Optional[float] = None
    gc_dxy_corr: Optional[float] = None
    btc_ixic_corr: Optional[float] = None

    term_spread_2s10s_mean_bp: Optional[float] = None
    cn_us_spread_10y_mean_pp: Optional[float] = None

    curve20_lead_corr_median: Optional[float] = None
    curve20_lead_share_pos: Optional[float] = None


class MacroMarketDailyRow(BaseModel):
    """One analysis.macro_market_daily row (grain: ChinaBond curve date)
    — the US / global overnight moves into the CN day, the CGB yield
    changes, the rolling rates / gold / silver pass-through and the
    liquidity gauges."""

    date: object  # datetime.date at the write boundary

    spx_overnight_pct: Optional[float] = None
    ixic_overnight_pct: Optional[float] = None
    dxy_overnight_pct: Optional[float] = None
    btc_overnight_pct: Optional[float] = None
    gc_overnight_pct: Optional[float] = None
    si_overnight_pct: Optional[float] = None
    cl_overnight_pct: Optional[float] = None
    us10_overnight_bp: Optional[float] = None
    us2_overnight_bp: Optional[float] = None

    cn10_day_bp: Optional[float] = None
    cn30_day_bp: Optional[float] = None

    pt_corr_120: Optional[float] = None
    pt_corr_250: Optional[float] = None
    pt_beta_250: Optional[float] = None

    cn_us_spread_10y: Optional[float] = None

    sge_ret_pct: Optional[float] = None
    sge_ret_ag_pct: Optional[float] = None
    au_corr_120: Optional[float] = None
    au_beta_120: Optional[float] = None
    ag_corr_120: Optional[float] = None
    ag_beta_120: Optional[float] = None

    d2s10s_20d_bp: Optional[float] = None

    fdr007_omo7d_gap_bp: Optional[float] = None
    repo_outstanding: Optional[float] = None  # yuan (2026-12-09 unit consolidation)


class MacroPolicyEventRow(BaseModel):
    """One analysis.macro_policy_events row (grain: 7D OMO rate step) —
    the rate before / after and the CGB 10Y / CN equity-universe answers
    over the event day and the next 20 / 60 sessions from the pre-event
    close; a forward window is NULL until it has matured."""

    date: object  # datetime.date at the write boundary

    prev_rate: float
    new_rate: float
    change_bp: float

    cn10_day_bp: Optional[float] = None
    cn10_fwd20_bp: Optional[float] = None
    cn10_fwd60_bp: Optional[float] = None

    eq_day0_pct: Optional[float] = None
    eq_fwd20_pct: Optional[float] = None
    eq_fwd60_pct: Optional[float] = None
    n_codes: Optional[int] = None


_MODELS = {
    config.OVERNIGHT_PASSTHROUGH_TABLE: MacroOvernightPassthroughRow,
    config.MARKET_REGIME_TABLE: MacroMarketRegimeRow,
    config.MARKET_DAILY_TABLE: MacroMarketDailyRow,
    config.POLICY_EVENTS_TABLE: MacroPolicyEventRow,
}

# The DB column order per table (the frame's write boundary contract).
OUT_COLUMNS: dict[str, list[str]] = {
    table: list(model.model_fields.keys()) for table, model in _MODELS.items()
}

# The columns the write boundary treats as numbers per table (floats and
# the regime / events counts — ints stay python ints there).
OUT_NUMERIC_COLUMNS: dict[str, list[str]] = {
    table: [c for c in cols if c not in _TEXT_AND_DATE_COLUMNS]
    for table, cols in OUT_COLUMNS.items()
}

# Each table's primary key (database/sql/analysis/macro_*.sql).
KEY_COLUMNS: dict[str, list[str]] = {
    config.OVERNIGHT_PASSTHROUGH_TABLE: ["code", "date"],
    config.MARKET_REGIME_TABLE: ["date"],
    config.MARKET_DAILY_TABLE: ["date"],
    config.POLICY_EVENTS_TABLE: ["date"],
}

# Shorthands for the step modules.
OVERNIGHT_PASSTHROUGH_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.OVERNIGHT_PASSTHROUGH_TABLE]
MARKET_REGIME_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.MARKET_REGIME_TABLE]
MARKET_DAILY_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.MARKET_DAILY_TABLE]
POLICY_EVENTS_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.POLICY_EVENTS_TABLE]
