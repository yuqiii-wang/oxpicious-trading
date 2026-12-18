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
    "driver_code",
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
    per rolling window, the 5y cap window and the calendar-year corr.
    The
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

    corr_1y_1260: Optional[float] = None
    corr_5y_1260: Optional[float] = None
    corr_10y_1260: Optional[float] = None
    corr_30y_1260: Optional[float] = None

    ytd_corr_1y: Optional[float] = None
    ytd_corr_5y: Optional[float] = None
    ytd_corr_10y: Optional[float] = None
    ytd_corr_30y: Optional[float] = None


class DebtCurvePcaRow(BaseModel):
    """One analysis.debt_curve_pca row (grain: date). Only the slope
    factor's variance share and the three-factor share are persisted —
    the 2026-12-06 study measured no content in the near-constant
    level / curvature shares (and the loadings table was dropped with
    them)."""

    date: object

    level: float
    slope: float
    curvature: float
    var_share_slope: float
    var_share_top3: float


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

    # The SHORT-TERM SIGNAL RULE (period-invariant): the legacy per-
    # window triple (the UI overlay's contract — the primary top-2% bar's
    # high side) + the DETERMINATION LATTICE per (window x tail) — the
    # shifted top / bottom rank bars, the recently-high / low states and
    # their 0→1 entry edges, the vocabulary the hedge_pairs debt rules
    # read from this table (2026-12-02, user-directed "debt signal
    # should check from analysis debt data rather than ad-hoc
    # computation from somewhere else"; rsi6 added the same day,
    # user-directed "rsi 6 should also be present").
    range_pos_252: Optional[float] = None
    dist_high_252_bp: Optional[float] = None
    dist_low_252_bp: Optional[float] = None
    yrsi_30: Optional[float] = None
    yrsi_bar_30: Optional[float] = None
    recent_high_30: Optional[int] = None
    yrsi_bar_h2_30: Optional[float] = None
    yrsi_bar_l2_30: Optional[float] = None
    recent_high2_30: Optional[int] = None
    recent_low2_30: Optional[int] = None
    recent_high_ent2_30: Optional[int] = None
    recent_low_ent2_30: Optional[int] = None
    yrsi_bar_h5_30: Optional[float] = None
    yrsi_bar_l5_30: Optional[float] = None
    recent_high5_30: Optional[int] = None
    recent_low5_30: Optional[int] = None
    recent_high_ent5_30: Optional[int] = None
    recent_low_ent5_30: Optional[int] = None
    yrsi_25: Optional[float] = None
    yrsi_bar_25: Optional[float] = None
    recent_high_25: Optional[int] = None
    yrsi_bar_h2_25: Optional[float] = None
    yrsi_bar_l2_25: Optional[float] = None
    recent_high2_25: Optional[int] = None
    recent_low2_25: Optional[int] = None
    recent_high_ent2_25: Optional[int] = None
    recent_low_ent2_25: Optional[int] = None
    yrsi_bar_h5_25: Optional[float] = None
    yrsi_bar_l5_25: Optional[float] = None
    recent_high5_25: Optional[int] = None
    recent_low5_25: Optional[int] = None
    recent_high_ent5_25: Optional[int] = None
    recent_low_ent5_25: Optional[int] = None
    yrsi_6: Optional[float] = None
    yrsi_bar_6: Optional[float] = None
    recent_high_6: Optional[int] = None
    yrsi_bar_h2_6: Optional[float] = None
    yrsi_bar_l2_6: Optional[float] = None
    recent_high2_6: Optional[int] = None
    recent_low2_6: Optional[int] = None
    recent_high_ent2_6: Optional[int] = None
    recent_low_ent2_6: Optional[int] = None
    yrsi_bar_h5_6: Optional[float] = None
    yrsi_bar_l5_6: Optional[float] = None
    recent_high5_6: Optional[int] = None
    recent_low5_6: Optional[int] = None
    recent_high_ent5_6: Optional[int] = None
    recent_low_ent5_6: Optional[int] = None
    # The LONG RSI windows (2026-12-16, user-directed "study ma spread
    # stats audit such as rsi and trend etc … re-adjust the time … for
    # debt is less volatile" — the debt-window study
    # temp_scripts/debt_stm_stats_study_2026-12-16.py: on credit >=1Y
    # the recent-high entries at RSI(60)/(90) measure +13.3/+15.6 bp
    # above carry (hit 73-75%) vs the shipped windows' +7.6-9.3 — the
    # long windows carry the debt edge). Same triple + lattice shape.
    yrsi_60: Optional[float] = None
    yrsi_bar_60: Optional[float] = None
    recent_high_60: Optional[int] = None
    yrsi_bar_h2_60: Optional[float] = None
    yrsi_bar_l2_60: Optional[float] = None
    recent_high2_60: Optional[int] = None
    recent_low2_60: Optional[int] = None
    recent_high_ent2_60: Optional[int] = None
    recent_low_ent2_60: Optional[int] = None
    yrsi_bar_h5_60: Optional[float] = None
    yrsi_bar_l5_60: Optional[float] = None
    recent_high5_60: Optional[int] = None
    recent_low5_60: Optional[int] = None
    recent_high_ent5_60: Optional[int] = None
    recent_low_ent5_60: Optional[int] = None
    yrsi_90: Optional[float] = None
    yrsi_bar_90: Optional[float] = None
    recent_high_90: Optional[int] = None
    yrsi_bar_h2_90: Optional[float] = None
    yrsi_bar_l2_90: Optional[float] = None
    recent_high2_90: Optional[int] = None
    recent_low2_90: Optional[int] = None
    recent_high_ent2_90: Optional[int] = None
    recent_low_ent2_90: Optional[int] = None
    yrsi_bar_h5_90: Optional[float] = None
    yrsi_bar_l5_90: Optional[float] = None
    recent_high5_90: Optional[int] = None
    recent_low5_90: Optional[int] = None
    recent_high_ent5_90: Optional[int] = None
    recent_low_ent5_90: Optional[int] = None
    # The MA TREND block (2026-12-16, the same study): the yield's SMA
    # per window + the above/below state + the cross edges, and the
    # debt-sized alignment chain y>ma20>ma60>ma120 — the 0..3 leg score
    # (NULL until every leg's window warms up; 0 IS a meaningful score)
    # and the full-stack entry/exit edges (the study's measured timing
    # stat: the stack BREAK on credit >=1Y +24.1 bp hit 86% t 27.7
    # 7/7y; the score-0 bear mirror is a definitional gauge).
    yma_20: Optional[float] = None
    yma_state_20: Optional[int] = None
    yma_cross_up_20: Optional[int] = None
    yma_cross_dn_20: Optional[int] = None
    yma_60: Optional[float] = None
    yma_state_60: Optional[int] = None
    yma_cross_up_60: Optional[int] = None
    yma_cross_dn_60: Optional[int] = None
    yma_120: Optional[float] = None
    yma_state_120: Optional[int] = None
    yma_cross_up_120: Optional[int] = None
    yma_cross_dn_120: Optional[int] = None
    ma_align_score: Optional[float] = None
    ma_stack_ent: Optional[int] = None
    ma_stack_exit: Optional[int] = None
    ma_bear_stack_ent: Optional[int] = None
    ma_bear_stack_exit: Optional[int] = None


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


class DebtRsiRankRow(BaseModel):
    """One analysis.debt_rsi_ranks row (grain: curve x tenor x date) —
    ordinal rank of each Wilder yield-RSI window (30 primary / 25
    secondary / 6 the fastest, 2026-12-02 user-directed "rsi 6 should
    also be present"; 60 + 90 the LONG windows added 2026-12-16 by the
    debt-window study) within the (curve, tenor) series' own TRAILING
    1260-row window: 1 = highest yield-RSI, N = lowest, earlier
    session wins ties, dense 1..N; NULL where that window's yrsi_<w>
    is NULL."""

    curve: str
    tenor: int = Field(description="the 'bond_tenor' label code")
    date: object  # datetime.date at the write boundary

    rank_yrsi_30: Optional[int] = None
    rank_yrsi_25: Optional[int] = None
    rank_yrsi_6: Optional[int] = None
    # The LONG windows (2026-12-16, the debt-window study — the config's
    # CURVE_RULE_RSI_WINDOWS gained 60 + 90; see DebtRoofFloorLineRow).
    rank_yrsi_60: Optional[int] = None
    rank_yrsi_90: Optional[int] = None


class DebtPolicyBoundRow(BaseModel):
    """One analysis.debt_policy_bound row (grain: curve x tenor x date) —
    the policy-bound signal (政策利率边界): the yield's spread to the
    policy LABEL rate (the 7D OMO step through 2026-10-30, then the
    overnight reverse repo 1.25% from 2026-11-02), its trailing-504
    band (P + q05/q95 of the PRIOR sessions' spreads) and percentile
    rank, and the episode-first hysteresis machine on the rank (2026-12-13
    density study: BUY the top-zone entry, graded band_entry_deep when it
    opens at >= .95; SELL the hysteresis exit at <= .60; the deep_test
    context marker while held). All state columns are NULL until their
    windows warm up (the rank/band at 404 observed spreads, the stance at
    the 120th row). stance / event_action are static.label_dim 'action'
    codes (0 buy | 1 sell); event_action is non-NULL only on the emitted
    trigger days, with event_rule the static.label_dim 'debt_pb_rule'
    class code of the rule that fired. The treasury legs (curve 'cgb')
    carry the band/rank context only — their stance/event columns are
    NULL (every CGB machine cell measured placebo-grade)."""

    curve: str
    tenor: int = Field(description="the 'bond_tenor' label code")
    date: object  # datetime.date at the write boundary

    yield_pct: float
    policy_rate: Optional[float] = None
    spread_bp: Optional[float] = None
    band_lower_pct: Optional[float] = None
    band_upper_pct: Optional[float] = None
    spread_rank: Optional[float] = None
    zone_top_peak_rank: Optional[float] = None
    zone_floor_trough_rank: Optional[float] = None
    stance: Optional[int] = None
    event_action: Optional[int] = None
    event_rule: Optional[int] = Field(
        default=None,
        description="the fired rule class ('debt_pb_rule' label code); "
        "non-NULL only where event_action is non-NULL")


class DebtSeesawSignalRow(BaseModel):
    """One analysis.debt_seesaw_signal row (grain: curve x tenor x
    date) — the Stock-Bond See-Saw signal (股债跷跷板, 2026-12-07;
    refactored onto the 2026-12-13 density study): the bond's own
    see-saw rule classes per ChinaBond yield series. BUY (action 0) =
    the yield-high turn ladder — high_turn (back inside its
    point-in-time trailing-year 10/90 band after >= 3 rows above),
    graded high_turn_deep when the ended streak was >= 5 rows above
    the 5/95 band, plus high_turn_120 (the quarter-band turn); SELL
    (action 1) = the DRIVER index's blow-off (its Wilder RSI past its
    own shifted trailing top-tail bar) episode-first (K=5) while the
    yield sits in its bottom-third trailing-year zone and the see-saw
    gate is on (c120 > 0.05 — the risk-appetite rotation). The see-saw
    corr gauges (the driver's daily return vs the series' yield change)
    ride the rows as CONTEXT. The driver's state columns ride every row
    (the panel's live logic state). stance / event_action are
    static.label_dim 'action' codes (0 buy | 1 sell); stance is NULL
    until the first event (the type makes no default claim);
    event_action is non-NULL only on the emitted trigger days, with
    event_rule the static.label_dim 'debt_ss_rule' class code.
    hi_streak / hi_turn / driver_blowoff are 0/1 flags (plain state
    bits, no label vocabulary)."""

    curve: str
    tenor: int = Field(description="the 'bond_tenor' label code")
    date: object  # datetime.date at the write boundary

    yield_pct: float
    driver_code: str = Field(description="the equity driver (config "
                             "seesaw_signal_driver_code)")
    driver_rsi: Optional[float] = None
    driver_rsi_bar: Optional[float] = None
    driver_blowoff: Optional[int] = None  # 0/1
    seesaw_c60: Optional[float] = None
    seesaw_c120: Optional[float] = None
    yield_pos: Optional[float] = None
    yield_dlo_bp: Optional[float] = None
    band_hi_pct: Optional[float] = Field(
        default=None,
        description="the REGULAR band's high — the prior-252-row 90th "
        "pct, shifted (the 10/90 band the turn rule reads)")
    hi_streak: Optional[int] = None  # 0/1
    high_run: Optional[int] = None
    hi_turn: Optional[int] = None  # 0/1
    stance: Optional[int] = None
    event_action: Optional[int] = None
    event_rule: Optional[int] = Field(
        default=None,
        description="the fired rule class ('debt_ss_rule' label code); "
        "non-NULL only where event_action is non-NULL")


_MODELS = {
    config.EQUITY_PREMIUM_TABLE: DebtEquityPremiumRow,
    config.STOCK_BOND_SEESAW_TABLE: DebtStockBondSeesawRow,
    config.CURVE_PCA_TABLE: DebtCurvePcaRow,
    config.CARRY_TABLE: DebtCarryRow,
    config.NCD_POLICY_SPREAD_TABLE: DebtNcdPolicySpreadRow,
    config.CN_US_SPREAD_TABLE: DebtCnUsSpreadRow,
    config.YIELD_STREAKS_TABLE: DebtYieldStreaksRow,
    config.DEBT_ROOF_FLOOR_LINES_TABLE: DebtRoofFloorLineRow,
    config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE: DebtRoofFloorEstimateRow,
    config.DEBT_RSI_RANKS_TABLE: DebtRsiRankRow,
    config.POLICY_BOUND_TABLE: DebtPolicyBoundRow,
    config.SEESAW_SIGNAL_TABLE: DebtSeesawSignalRow,
}

# The DB column order per table (the frame's write boundary contract).
OUT_COLUMNS: dict[str, list[str]] = {
    table: list(model.model_fields.keys()) for table, model in _MODELS.items()
}

# The columns the write boundary treats as numbers per table (floats;
# the int-typed model fields stay python ints at the boundary).
OUT_NUMERIC_COLUMNS: dict[str, list[str]] = {
    table: [c for c in cols if c not in _TEXT_AND_DATE_COLUMNS]
    for table, cols in OUT_COLUMNS.items()
}

# Each table's primary key (database/sql/analysis/debt_*.sql).
KEY_COLUMNS: dict[str, list[str]] = {
    config.EQUITY_PREMIUM_TABLE: ["code", "date"],
    config.STOCK_BOND_SEESAW_TABLE: ["code", "date"],
    config.CURVE_PCA_TABLE: ["date"],
    config.CARRY_TABLE: ["date"],
    config.NCD_POLICY_SPREAD_TABLE: ["date"],
    config.CN_US_SPREAD_TABLE: ["date"],
    config.YIELD_STREAKS_TABLE: [
        "curve", "tenor", "period", "pct_type", "start_date", "end_date"],
    config.DEBT_ROOF_FLOOR_LINES_TABLE: ["curve", "tenor", "date", "period"],
    config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE: [
        "curve", "tenor", "date", "period", "method"],
    config.DEBT_RSI_RANKS_TABLE: ["curve", "tenor", "date"],
    config.POLICY_BOUND_TABLE: ["curve", "tenor", "date"],
    config.SEESAW_SIGNAL_TABLE: ["curve", "tenor", "date"],
}

# Shorthands for the step modules.
EQUITY_PREMIUM_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.EQUITY_PREMIUM_TABLE]
STOCK_BOND_SEESAW_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.STOCK_BOND_SEESAW_TABLE]
CURVE_PCA_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CURVE_PCA_TABLE]
CARRY_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CARRY_TABLE]
NCD_POLICY_SPREAD_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.NCD_POLICY_SPREAD_TABLE]
CN_US_SPREAD_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.CN_US_SPREAD_TABLE]
YIELD_STREAKS_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.YIELD_STREAKS_TABLE]
ROOF_FLOOR_LINES_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.DEBT_ROOF_FLOOR_LINES_TABLE]
ROOF_FLOOR_ESTIMATES_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE]
RSI_RANKS_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.DEBT_RSI_RANKS_TABLE]
POLICY_BOUND_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.POLICY_BOUND_TABLE]
SEESAW_SIGNAL_OUT_COLUMNS: list[str] = OUT_COLUMNS[config.SEESAW_SIGNAL_TABLE]
