"""Row contracts for the debt-analytics pipeline (class-first per
oxpicious-dev-conventions — pydantic carriers crossing module
boundaries; they never ride inside frame compute, materializing only at
the write boundary). Each model mirrors its table's DDL under
database/sql/analysis/; OUT_COLUMNS / OUT_NUMERIC_COLUMNS derive from
the field order so the frame->row contract stays single-sourced."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from analysis.debt_analytics import config

# The frame columns the write boundary does NOT treat as numbers.
# (`curve` / `start_date` / `end_date` belong to the yield-streaks
# episodes table — debt_yield_streaks has no `date` column;
# high_date_over_period / low_date_over_period / high_2nd_date_over_period
# / low_2nd_date_over_period belong to the roof/floor lines table — the
# anchor DATE columns.)
_TEXT_AND_DATE_COLUMNS = (
    "code", "date", "curve", "start_date", "end_date",
    "high_date_over_period", "low_date_over_period",
    "high_2nd_date_over_period", "low_2nd_date_over_period",
)


class DebtEquityPremiumRow(BaseModel):
    """One analysis.debt_equity_premium row (grain: index x date)."""

    code: str
    date: object  # datetime.date at the write boundary

    pe: float
    earnings_yield: float
    cb_10y: float
    erp: float
    erp_mean_756: Optional[float] = None
    erp_std_756: Optional[float] = None
    erp_z_756: Optional[float] = None
    erp_pct_rank: Optional[float] = None


class DebtStockBondSeesawRow(BaseModel):
    """One analysis.debt_stock_bond_seesaw row (grain: index x date) —
    the index return against the CGB yield change; corr / beta per tenor
    per rolling window, the expanding and the calendar-year corr. The
    first differences and every statistic are NULL where undefined."""

    code: str
    date: object  # datetime.date at the write boundary

    close: float
    cb_1y: Optional[float] = None
    cb_5y: Optional[float] = None
    cb_10y: float
    cb_30y: Optional[float] = None
    ret_pct: Optional[float] = None
    dy_1y_bp: Optional[float] = None
    dy_5y_bp: Optional[float] = None
    dy_10y_bp: Optional[float] = None
    dy_30y_bp: Optional[float] = None

    corr_1y_20: Optional[float] = None
    corr_1y_60: Optional[float] = None
    corr_1y_120: Optional[float] = None
    corr_5y_20: Optional[float] = None
    corr_5y_60: Optional[float] = None
    corr_5y_120: Optional[float] = None
    corr_10y_20: Optional[float] = None
    corr_10y_60: Optional[float] = None
    corr_10y_120: Optional[float] = None
    corr_30y_20: Optional[float] = None
    corr_30y_60: Optional[float] = None
    corr_30y_120: Optional[float] = None

    beta_1y_20: Optional[float] = None
    beta_1y_60: Optional[float] = None
    beta_1y_120: Optional[float] = None
    beta_5y_20: Optional[float] = None
    beta_5y_60: Optional[float] = None
    beta_5y_120: Optional[float] = None
    beta_10y_20: Optional[float] = None
    beta_10y_60: Optional[float] = None
    beta_10y_120: Optional[float] = None
    beta_30y_20: Optional[float] = None
    beta_30y_60: Optional[float] = None
    beta_30y_120: Optional[float] = None

    exp_corr_1y: Optional[float] = None
    exp_corr_5y: Optional[float] = None
    exp_corr_10y: Optional[float] = None
    exp_corr_30y: Optional[float] = None

    ytd_corr_1y: Optional[float] = None
    ytd_corr_5y: Optional[float] = None
    ytd_corr_10y: Optional[float] = None
    ytd_corr_30y: Optional[float] = None


class DebtCurvePcaRow(BaseModel):
    """One analysis.debt_curve_pca row (grain: date)."""

    date: object

    level: float
    slope: float
    curvature: float
    var_share_level: float
    var_share_slope: float
    var_share_curvature: float
    var_share_top3: float


class DebtCurvePcaLoadingsRow(BaseModel):
    """One analysis.debt_curve_pca_loadings row (grain: date x tenor)."""

    date: object
    tenor: int = Field(description="the 'bond_tenor' label code")

    level_load: float
    slope_load: float
    curvature_load: float


class DebtCarryRow(BaseModel):
    """One analysis.debt_carry row (grain: date) — percentage points per
    year; no 1Y roll-down (a one-year bond has no 0Y curve point)."""

    date: object

    funding_rate: float

    carry_1y: float
    carry_2y: float
    carry_3y: float
    carry_5y: float
    carry_7y: float
    carry_10y: float
    carry_15y: float
    carry_20y: float
    carry_30y: float

    rolldown_2y: float
    rolldown_3y: float
    rolldown_5y: float
    rolldown_7y: float
    rolldown_10y: float
    rolldown_15y: float
    rolldown_20y: float
    rolldown_30y: float

    excess_return_1y: float
    excess_return_2y: float
    excess_return_3y: float
    excess_return_5y: float
    excess_return_7y: float
    excess_return_10y: float
    excess_return_15y: float
    excess_return_20y: float
    excess_return_30y: float


class DebtNcdPolicySpreadRow(BaseModel):
    """One analysis.debt_ncd_policy_spread row (grain: date) — the
    policy-rate steps and their spreads are NULL where unknown."""

    date: object

    ncd_aaa_1y: float
    ncd_aa_plus_1y: float
    ncd_aa_1y: float
    mlf_rate: Optional[float] = None
    omo_rate_7d: Optional[float] = None

    ncd_spread_mlf_aaa: Optional[float] = None
    ncd_spread_mlf_aa_plus: Optional[float] = None
    ncd_spread_mlf_aa: Optional[float] = None
    ncd_spread_omo_aaa: Optional[float] = None
    ncd_spread_omo_aa_plus: Optional[float] = None
    ncd_spread_omo_aa: Optional[float] = None


class DebtCnUsSpreadRow(BaseModel):
    """One analysis.debt_cn_us_spread row (grain: date) — the matched
    CGB / US Treasury yields at the four tenors and the CGB−UST spreads
    (percentage points)."""

    date: object

    cb_2y: float
    cb_5y: float
    cb_10y: float
    cb_30y: float
    us_2y: float
    us_5y: float
    us_10y: float
    us_30y: float

    spread_2y: float
    spread_5y: float
    spread_10y: float
    spread_30y: float


class DebtYieldStreaksRow(BaseModel):
    """One analysis.debt_yield_streaks row (grain: curve x tenor x
    period x pct_type x episode) — one band-break excursion streak of
    one ChinaBond yield series (the yield stayed above / below its own
    trailing percentile band). The SIDE is not stored: derived at query
    time by comparing end_value against band_high / band_low."""

    curve: str
    tenor: int = Field(description="the 'bond_tenor' label code")
    period: int
    pct_type: int
    start_date: object  # datetime.date at the write boundary
    end_date: object    # datetime.date at the write boundary

    start_value: float
    end_value: float
    max_value: float
    min_value: float
    band_high: float
    band_low: float
    std_dev: float
    day_count: int


class DebtRoofFloorLineRow(BaseModel):
    """One analysis.debt_roof_floor_lines row (grain: curve x tenor x
    date x period) — one ChinaBond yield series' roof/floor ANCHOR
    LINES at one window: the window's top + 2nd yield highs (the roof
    line's two points, with its per-session slope) and the mirror lows
    (the floor), plus the move from each side's LAST anchor. Every
    level is a YIELD level (%; the kernel's high = low = price). The
    MA-Spread anchor lines' semantics (mov_ave_spreads_roof_and_floor_
    lines) on the yield-streaks registry; rows start at a series' FIRST
    published session (partial windows are legitimate anchor levels).
    The SHORT-TERM SIGNAL RULE columns (range_pos_252 / the distances /
    the RSI windows' levels, bars and recent-high states) are
    PERIOD-INVARIANT — one value per series per session, repeated onto
    every window row exactly like ``yield_pct``; NULL before their
    windows warm up."""

    curve: str
    tenor: int = Field(description="the 'bond_tenor' label code")
    date: object  # datetime.date at the write boundary
    period: int   # the window in published sessions

    yield_pct: float

    high_over_period: Optional[float] = None
    high_date_over_period: Optional[object] = None
    low_over_period: Optional[float] = None
    low_date_over_period: Optional[object] = None
    high_2nd_over_period: Optional[float] = None
    high_2nd_date_over_period: Optional[object] = None
    low_2nd_over_period: Optional[float] = None
    low_2nd_date_over_period: Optional[object] = None
    high_line_slope_over_period: Optional[float] = None
    low_line_slope_over_period: Optional[float] = None

    change_since_last_high: Optional[float] = None
    days_since_last_high: Optional[int] = None
    change_since_last_low: Optional[float] = None
    days_since_last_low: Optional[int] = None

    # The SHORT-TERM SIGNAL RULE (period-invariant).
    range_pos_252: Optional[float] = None
    dist_high_252_bp: Optional[float] = None
    dist_low_252_bp: Optional[float] = None
    yrsi_30: Optional[float] = None
    yrsi_bar_30: Optional[float] = None
    recent_high_30: Optional[int] = None
    yrsi_25: Optional[float] = None
    yrsi_bar_25: Optional[float] = None
    recent_high_25: Optional[int] = None


class DebtRoofFloorEstimateRow(BaseModel):
    """One analysis.debt_roof_floor_estimates row (grain: curve x tenor
    x date x period x method) — the estimated roof (resistance on the
    YIELD) / floor (support) level AT `date` under one quantitative
    method, from the strictly-causal rolling window ending there. The
    method is the SHARED static.label_dim 'roof_floor_method' code
    (trendline 0 / donchian 1 / quantile 2 / channel 3 / boll 4 /
    median 5 — the same codes analysis.mov_ave_spreads_roof_floor_
    estimates stores). is_recently_breached: ALL of the last 5
    published sessions beyond the d-5 line."""

    curve: str
    tenor: int = Field(description="the 'bond_tenor' label code")
    date: object  # datetime.date at the write boundary
    period: int   # the window in published sessions
    method: int = Field(description="the 'roof_floor_method' label code")

    yield_pct: float

    roof_estimate: Optional[float] = None
    floor_estimate: Optional[float] = None
    is_recently_breached: bool = False


_MODELS = {
    config.EQUITY_PREMIUM_TABLE: DebtEquityPremiumRow,
    config.STOCK_BOND_SEESAW_TABLE: DebtStockBondSeesawRow,
    config.CURVE_PCA_TABLE: DebtCurvePcaRow,
    config.CURVE_PCA_LOADINGS_TABLE: DebtCurvePcaLoadingsRow,
    config.CARRY_TABLE: DebtCarryRow,
    config.NCD_POLICY_SPREAD_TABLE: DebtNcdPolicySpreadRow,
    config.CN_US_SPREAD_TABLE: DebtCnUsSpreadRow,
    config.YIELD_STREAKS_TABLE: DebtYieldStreaksRow,
    config.DEBT_ROOF_FLOOR_LINES_TABLE: DebtRoofFloorLineRow,
    config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE: DebtRoofFloorEstimateRow,
}

# The DB column order per table (the frame's write boundary contract).
OUT_COLUMNS: dict[str, list[str]] = {
    table: list(model.model_fields.keys()) for table, model in _MODELS.items()
}

# The columns the write boundary treats as numbers per table (floats,
# plus the loadings' int16 tenor code — ints stay python ints there).
OUT_NUMERIC_COLUMNS: dict[str, list[str]] = {
    table: [c for c in cols if c not in _TEXT_AND_DATE_COLUMNS]
    for table, cols in OUT_COLUMNS.items()
}

# Each table's primary key (database/sql/analysis/debt_*.sql).
KEY_COLUMNS: dict[str, list[str]] = {
    config.EQUITY_PREMIUM_TABLE: ["code", "date"],
    config.STOCK_BOND_SEESAW_TABLE: ["code", "date"],
    config.CURVE_PCA_TABLE: ["date"],
    config.CURVE_PCA_LOADINGS_TABLE: ["date", "tenor"],
    config.CARRY_TABLE: ["date"],
    config.NCD_POLICY_SPREAD_TABLE: ["date"],
    config.CN_US_SPREAD_TABLE: ["date"],
    config.YIELD_STREAKS_TABLE: [
        "curve", "tenor", "period", "pct_type", "start_date", "end_date"],
    config.DEBT_ROOF_FLOOR_LINES_TABLE: ["curve", "tenor", "date", "period"],
    config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE: [
        "curve", "tenor", "date", "period", "method"],
}

# Shorthands for the step modules.
EQUITY_PREMIUM_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.EQUITY_PREMIUM_TABLE]
STOCK_BOND_SEESAW_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.STOCK_BOND_SEESAW_TABLE]
CURVE_PCA_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CURVE_PCA_TABLE]
CURVE_PCA_LOADINGS_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CURVE_PCA_LOADINGS_TABLE]
CARRY_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CARRY_TABLE]
NCD_POLICY_SPREAD_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.NCD_POLICY_SPREAD_TABLE]
CN_US_SPREAD_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CN_US_SPREAD_TABLE]
YIELD_STREAKS_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.YIELD_STREAKS_TABLE]
ROOF_FLOOR_LINES_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.DEBT_ROOF_FLOOR_LINES_TABLE]
ROOF_FLOOR_ESTIMATES_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE]
