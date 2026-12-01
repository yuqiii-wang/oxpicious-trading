"""Config for analysis.debt_analytics — the debt / rates analytics behind
the Analysis app's "Debt" tab (/analysis/debt). One frozen config: every
window, tenor set and verified schedule the pipeline uses lives here."""
from __future__ import annotations

from dataclasses import dataclass

from _common.labels import BOND_TENOR_CODE, CREDIT_CURVE_CODE, SEC_TYPE_CODE

# --- output tables (database/sql/analysis/debt_*.sql) --------------------
EQUITY_PREMIUM_TABLE = "analysis.debt_equity_premium"
STOCK_BOND_SEESAW_TABLE = "analysis.debt_stock_bond_seesaw"
CURVE_PCA_TABLE = "analysis.debt_curve_pca"
CURVE_PCA_LOADINGS_TABLE = "analysis.debt_curve_pca_loadings"
CARRY_TABLE = "analysis.debt_carry"
NCD_POLICY_SPREAD_TABLE = "analysis.debt_ncd_policy_spread"
CN_US_SPREAD_TABLE = "analysis.debt_cn_us_spread"
YIELD_STREAKS_TABLE = "analysis.debt_yield_streaks"
DEBT_ROOF_FLOOR_LINES_TABLE = "analysis.debt_roof_floor_lines"
DEBT_ROOF_FLOOR_ESTIMATES_TABLE = "analysis.debt_roof_floor_estimates"

# The two per-index tables' RUN SCOPE is never a constant here: it is the
# passed --codes argument (_common.code_scope.CodeScope — no --codes =
# every index code, the nightly / dev scope since 2026-11-29; --codes
# test = the named test scope; --code = the pages' on-demand one-index
# build).

# The bond-curve tenors the curve PCA and the carry table share: each
# stats.debt_treasury column with its maturity in years, ascending. The
# sub-1Y money-market tenors and the 40Y / 50Y ultra-longs stay out —
# the analytics describe the bond curve.
CURVE_TENORS: tuple[tuple[str, float], ...] = (
    ("cb_1y", 1.0), ("cb_2y", 2.0), ("cb_3y", 3.0), ("cb_5y", 5.0),
    ("cb_7y", 7.0), ("cb_10y", 10.0), ("cb_15y", 15.0), ("cb_20y", 20.0),
    ("cb_30y", 30.0),
)

# The single-rate MLF tenders the PBoC's OMO transaction bulletins
# stopped carrying after 2024-08 — verified against the PBoC's monthly
# "中期借贷便利开展情况" pages: 2024-09-25 cut the rate to 2.00% and the
# five following tenders priced at the same 2.00%. 2025-02-25 is the
# LAST single-rate MLF operation — from 2025-03-25 the MLF is a
# fixed-quantity, multiple-price (美式) tender with no single rate, so
# the MLF leg of the funding gauge ends there by design.
MLF_TENDER_SCHEDULE: tuple[tuple[str, float], ...] = (
    ("2024-09-25", 2.00), ("2024-10-25", 2.00), ("2024-11-25", 2.00),
    ("2024-12-25", 2.00), ("2025-01-24", 2.00), ("2025-02-25", 2.00),
)

# The stock-bond see-saw (股债跷跷板): the CGB tenors the index return is
# correlated against — the policy-anchored 1Y end, the 10Y headline, the
# 30Y long end and 5Y between (a subset of CURVE_TENORS), and the rolling
# windows in rows (the 2026-11-29 study's 60-session headline plus a
# one-month and a half-year reading).
SEESAW_TENORS: tuple[str, ...] = ("cb_1y", "cb_5y", "cb_10y", "cb_30y")
SEESAW_WINDOWS: tuple[int, ...] = (20, 60, 120)

# The yield streaks (收益率破区间区间段) — the band-break episode grid,
# the PE card's (analysis.pe_pct_streaks) combo set: the trailing
# windows in published observations (~1 / 2 / 3 / 5 interbank years)
# and the band tightness pct ([pct, 100-pct] percentiles).
YIELD_STREAKS_PERIODS: tuple[int, ...] = (252, 504, 756, 1260)
YIELD_STREAKS_PCTS: tuple[int, ...] = (1, 5, 10)

# The SHORT-TERM SIGNAL RULE (短期高低位's rule — the trailing-range
# position + the recent-high determination) — its range window and the
# fresh-extreme lookback: the trailing-range window (~1 interbank year;
# the range_pos_252 / dist_*_252_bp column names' 252) and the Wilder
# RSI windows on the yield (30 primary / 25 secondary — the hedge_pairs
# debt rules' HP_DEBT_RSI_WINDOWS, not the equity grid).
CURVE_RULE_RANGE_WINDOW: int = 252
CURVE_RULE_RSI_WINDOWS: tuple[int, ...] = (30, 25)

# The roof/floor trendlines + level estimates (压力支撑趋势线) — the
# MA-Spread roof/floor stack ported to the yield series: the anchor-line
# windows in published sessions (the mov_ave_spread ESTIMATE_WINDOWS set
# — the 20d is not a roof/floor window: its top + 2nd anchors nearly
# coincide, degenerating the lines). The step owns the SERIES registry
# (build_yield_observation_frame — the yield-streaks registry: the
# treasury curve + the 12 credit curves); the METHOD registry is the
# SHARED static.label_dim 'roof_floor_method' vocabulary — no codes
# here, the kernel's ESTIMATE_METHOD_CODE map owns it (trendline 0 /
# donchian 1 / quantile 2 / channel 3 / boll 4 / median 5). The lines
# table also carries the SHORT-TERM SIGNAL RULE columns (see
# CURVE_RULE_* below).
ROOF_FLOOR_WINDOWS: tuple[int, ...] = (60, 120, 252, 504, 756, 1260)


@dataclass(frozen=True)
class DebtAnalyticsConfig:
    """Every knob of the four steps (the defaults ARE the shipped
    definitions documented in the tables' DDL)."""

    # --- equity premium -------------------------------------------------
    sec_type_index: int = SEC_TYPE_CODE["index"]
    erp_benchmark: str = "cb_10y"   # the risk-free leg
    erp_window: int = 756           # 3 x 252 trading days
    erp_min_obs: int = 250          # obs before the channel / rank exists

    # --- stock-bond see-saw ---------------------------------------------
    seesaw_tenors: tuple[str, ...] = SEESAW_TENORS
    seesaw_headline: str = "cb_10y"  # a row exists only where it publishes
    seesaw_windows: tuple[int, ...] = SEESAW_WINDOWS
    # a rolling window needs half its pairs; the expanding corr this many
    # pairs; a calendar year's YTD corr this many
    seesaw_min_expanding: int = 120
    seesaw_min_ytd: int = 20

    # --- curve PCA + carry share the tenor set --------------------------
    curve_tenors: tuple[tuple[str, float], ...] = CURVE_TENORS
    pca_min_changes: int = 120      # changes before the expanding fit starts
    curvature_belly: str = "cb_2y"  # the butterfly the curvature score is restated on

    # --- NCD vs policy rates --------------------------------------------
    ncd_curves: tuple[tuple[str, int], ...] = (
        ("ncd_aaa", CREDIT_CURVE_CODE["ncd_aaa"]),
        ("ncd_aa_plus", CREDIT_CURVE_CODE["ncd_aa_plus"]),
        ("ncd_aa", CREDIT_CURVE_CODE["ncd_aa"]),
    )
    ncd_tenor: int = BOND_TENOR_CODE["1y"]
    tender_carry_days: int = 62     # monthly cadence + grace; then a rate is unknown
    mlf_tender_schedule: tuple[tuple[str, float], ...] = MLF_TENDER_SCHEDULE

    # --- CN-US spread (中美利差) -----------------------------------------
    # (curve column, us column, output suffix) — the matched tenors; the
    # US leg rides stats.us_treasury's par yields (the US banking-day
    # calendar), the CGB leg stats.debt_treasury's.
    cn_us_tenors: tuple[tuple[str, str, str], ...] = (
        ("cb_2y", "us_2y", "2y"),
        ("cb_5y", "us_5y", "5y"),
        ("cb_10y", "us_10y", "10y"),
        ("cb_30y", "us_30y", "30y"),
    )

    # --- yield streaks (band-break high/low episodes) --------------------
    # The treasury series (curve key + the cb_<tenor> columns) and the
    # CREDIT curves' standard tenors ('bond_tenor' codes 1y / 3y / 5y /
    # 10y — NCD publishes 1y only, and a curve without a tenor simply
    # produces no series).
    yield_streaks_curve: str = "cgb"
    yield_streaks_tenors: tuple[str, ...] = ("cb_1y", "cb_5y", "cb_10y", "cb_30y")
    yield_streaks_credit_tenor_codes: tuple[int, ...] = (
        BOND_TENOR_CODE["1y"], BOND_TENOR_CODE["3y"],
        BOND_TENOR_CODE["5y"], BOND_TENOR_CODE["10y"],
    )
    yield_streaks_periods: tuple[int, ...] = YIELD_STREAKS_PERIODS
    yield_streaks_pcts: tuple[int, ...] = YIELD_STREAKS_PCTS
    yield_streaks_min_periods: int = 252
    # In-band re-entries of up to this many consecutive published
    # observations are bridged into the running streak (the PE card's
    # tolerance).
    yield_streaks_gap_tolerance: int = 5

    # --- roof/floor trendlines + level estimates -------------------------
    # The series registry (build_yield_observation_frame): EVERY published
    # tenor — the treasury curve reads all its bond tenors (the
    # curve-PCA/carry column set below) and the credit curves arrive
    # UNFILTERED (the fetch keeps every (curve, tenor) pair
    # stats.debt_credit_curve publishes; NCD's 6m/9m included). 2026-12-01
    # (user-directed): the UI's tenor pick moved INTO the classification
    # nav as the next-level filter, so the registry must offer each
    # curve's whole published tenor ladder — derived from the sources,
    # never a pinned list. Every anchor / estimate is a YIELD level (no
    # intraday range: the kernel's high = low = price).
    roof_floor_curve: str = "cgb"
    roof_floor_tenors: tuple[str, ...] = tuple(
        col for col, _ in CURVE_TENORS
    )
    roof_floor_windows: tuple[int, ...] = ROOF_FLOOR_WINDOWS

    # --- the SHORT-TERM SIGNAL RULE riding the roof/floor lines table ---
    # The 短期高低位 rule substrate (2026-12-01: the former stand-alone
    # analysis.debt_short_term_movements table folded into the roof/floor
    # lines rows — the roof/floor stack covers the yield + its trailing
    # envelope, so the rule columns ride there): the trailing-range
    # window (range_pos_252 / dist_*_252_bp) and the recent-high
    # determination (2026-11-30, user-directed "if debt yield is recently
    # high should buy, otherwise sell"; the studied winner,
    # temp_scripts/hp_debt_recent_state_study_2026-11-30.py: Wilder RSI
    # ON THE YIELD LEVEL ranked in its own shifted trailing-row history —
    # high yield-RSI = the yield stretched high = the bond at its
    # year-LOW price, the BUY polarity). The RSI WINDOWS are the
    # hedge_pairs debt rules' HP_DEBT_RSI_WINDOWS (30 primary / 25
    # secondary, deliberately NOT the equity grid — the equity-default 14
    # measured weaker), both at the top-2% tail; the kernel is the shared
    # analysis.trends _wilder_rsi.
    curve_rule_range_window: int = CURVE_RULE_RANGE_WINDOW
    curve_rule_rsi_windows: tuple[int, ...] = CURVE_RULE_RSI_WINDOWS
    curve_rule_rsi_tail_pct: int = 2
    curve_rule_rsi_rank_window: int = 252
    curve_rule_rsi_rank_min: int = 120

    @property
    def curve_columns(self) -> tuple[str, ...]:
        """The stats.debt_treasury yield columns, ascending maturity."""
        return tuple(col for col, _ in self.curve_tenors)

    @property
    def curve_years(self) -> tuple[float, ...]:
        """Each curve column's maturity in years (same order)."""
        return tuple(years for _, years in self.curve_tenors)

    @property
    def curve_tenor_codes(self) -> tuple[int, ...]:
        """Each curve column's 'bond_tenor' label code (same order — code
        order is ascending maturity, so ORDER BY tenor IS the curve)."""
        return tuple(BOND_TENOR_CODE[col[3:]] for col in self.curve_columns)

    @property
    def carry_suffixes(self) -> tuple[str, ...]:
        """The output-column tenor suffixes ("1y", "2y", ...)."""
        return tuple(col[3:] for col in self.curve_columns)

    @property
    def seesaw_suffixes(self) -> tuple[str, ...]:
        """The see-saw tenors' output-column suffixes ("1y", ..., "30y")."""
        return tuple(col[3:] for col in self.seesaw_tenors)

    @property
    def yield_streaks_treasury_legs(self) -> tuple[tuple[str, int], ...]:
        """The treasury streak series: each (cb_<tenor> column,
        'bond_tenor' label code) pair (same order)."""
        return tuple(
            (col, BOND_TENOR_CODE[col[3:]])
            for col in self.yield_streaks_tenors
        )

    @property
    def roof_floor_treasury_legs(self) -> tuple[tuple[str, int], ...]:
        """The treasury roof/floor series: each (cb_<tenor> column,
        'bond_tenor' label code) pair (same order)."""
        return tuple(
            (col, BOND_TENOR_CODE[col[3:]])
            for col in self.roof_floor_tenors
        )


CONFIG = DebtAnalyticsConfig()
