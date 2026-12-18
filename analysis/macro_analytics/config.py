"""Config for analysis.macro_analytics — the macro analytics behind the
Analysis app's Composites "Macro" card (/analysis/composites/macro). One frozen
config: every window, threshold and the verified series end the pipeline
uses lives here."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from _common.lookback import MAX_LOOKBACK

# --- output tables (database/sql/analysis/macro_*.sql) ---------------------
OVERNIGHT_PASSTHROUGH_TABLE = "analysis.macro_overnight_passthrough"
MARKET_REGIME_TABLE = "analysis.macro_market_regime"
MARKET_DAILY_TABLE = "analysis.macro_market_daily"
POLICY_EVENTS_TABLE = "analysis.macro_policy_events"

# The per-index table's RUN SCOPE is never a constant here: it is the
# passed --codes argument (_common.code_scope.CodeScope — no --codes =
# every index code, the nightly / dev scope; --codes test = the named
# test scope; --code = the page's on-demand one-index build).

# --- the US / global SOURCE series ------------------------------------------
# Which stats.us_index / stats.macro_basic_stats codes are read — the
# identifier of a source series (like naming a stats.debt_treasury
# column), never the run scope.
US_INDEX_SERIES: dict[str, str] = {
    "spx": "SPX", "ixic": "IXIC", "dxy": "DXY",
}
MACRO_DAILY_SERIES: dict[str, str] = {
    "gc": "GC", "si": "SI", "cl": "CL", "btc": "BTC",
    "au9999": "Au99.99", "ag9999": "Ag99.99",
}

# The SGE spot closes (CN calendar, same-date): the COMEX series each is
# read against — (COMEX series, the SGE day-return column of the market
# daily table, the pass-through column stem).
SGE_PASS_THROUGH: dict[str, tuple[str, str, str]] = {
    "au9999": ("gc", "sge_ret_pct", "au"),
    "ag9999": ("si", "sge_ret_ag_pct", "ag"),
}

# The US Treasury level columns (stats.us_treasury, % or percentage
# points) carried as session series: the yields and the 2s10s term
# spread (us_10y − us_2y).
US_TREASURY_SERIES: dict[str, str] = {
    "us2": "us_2y", "us10": "us_10y", "d2s10s": "term_spread_2s10s",
}

# --- the overnight pass-through (per index) --------------------------------
# The other overnight drivers carried on each per-index row next to the
# S&P 500: log-% session returns (macro_overnight_passthrough) and the
# UST yield changes in bp.
PASSTHROUGH_HEADLINE: str = "spx"
PASSTHROUGH_DRIVERS: tuple[str, ...] = ("spx", "ixic", "dxy", "gc", "btc")
PASSTHROUGH_YIELD_DRIVERS: tuple[str, ...] = ("us10",)
# The drivers whose 5y-cap-window corr with the index day return rides
# the per-index table (the S&P 500 has its own columns).
PASSTHROUGH_EXPANDING_DRIVERS: tuple[str, ...] = ("ixic", "dxy", "us10", "gc", "btc")
# Rolling windows in the index's own rows — the short ladder plus the
# 5y lookback cap window (2026-12-15; the long corr used to be EXPANDING
# since the index's first row, >= PASSTHROUGH_MIN_EXPANDING = 120 pairs).
# A rolling window needs half its pairs, a calendar year's YTD corr
# PASSTHROUGH_MIN_YTD pairs.
PASSTHROUGH_WINDOWS: tuple[int, ...] = (60, 120, 250)
PASSTHROUGH_CAP_WINDOW: int = MAX_LOOKBACK.rows
PASSTHROUGH_MIN_YTD: int = 20

# --- the 2s10s curve lead (per index) ---------------------------------------
# The 2s10s term spread's series key (US_TREASURY_SERIES) and the
# trailing CURVE_LEAD_CHANGE_ROWS change of it,
# against the index return over the CURVE_LEAD_HORIZON rows after the
# change is 20 rows old (closed windows only): trailing CURVE_LEAD_WINDOW
# rows (>= half the pairs) and the 5y cap window (was EXPANDING, >=
# CURVE_LEAD_MIN_EXPANDING = 250 pairs).
CURVE_LEAD_SERIES: str = "d2s10s"
CURVE_LEAD_CHANGE_ROWS: int = 20
CURVE_LEAD_HORIZON: int = 20
CURVE_LEAD_WINDOW: int = 250
CURVE_LEAD_CAP_WINDOW: int = MAX_LOOKBACK.rows

# --- the market daily table (per ChinaBond curve date) ----------------------
# The overnight drivers carried on each market day.
MARKET_DAILY_DRIVERS: tuple[str, ...] = ("spx", "ixic", "dxy", "btc", "gc", "si", "cl")
MARKET_DAILY_YIELD_DRIVERS: tuple[str, ...] = ("us10", "us2")
# The rates pass-through (CGB 10Y daily change on the US 10Y overnight
# change) over the trailing RATES_WINDOWS rows; the COMEX → SGE gold /
# silver pass-through over COMMODITY_WINDOW rows.
RATES_WINDOWS: tuple[int, ...] = (120, 250)
COMMODITY_WINDOW: int = 120
TERM_SPREAD_CHANGE_ROWS: int = 20

# --- the market regime table (per calendar half-year) -----------------------
# A period's medians run over the indices with >= REGIME_MIN_ROWS
# real-open rows in it; the US / global co-movements are period means of
# a REGIME_SMOOTH_WINDOW-row rolling corr.
REGIME_MIN_ROWS: int = 60
# A within-period correlation of one index needs this many pairs.
REGIME_MIN_PAIRS: int = 20
REGIME_SMOOTH_WINDOW: int = 60
TRADING_DAYS_PER_YEAR: int = 252

# --- the policy events (per 7D OMO rate step) -------------------------------
# The single 7D rate series runs through 2026-10-30 — the 2026-11 换锚
# moved the policy anchor to the OVERNIGHT reverse repo, so the later
# stats.debt_omo rows carry no 7D policy rate (the 2026-12-05 macro
# regions guide, pitfalls 2 and 4).
OMO_7D_SERIES_END: date = date(2026, 10, 30)
# The forward windows (rows after the pre-event row).
EVENT_HORIZONS: tuple[int, ...] = (20, 60)
# An index's event session is its first bar ON OR AFTER the event date
# (a step may land on a day the index did not trade); at most this many
# calendar days after it.
EVENT_MAX_GAP_DAYS: int = 14


@dataclass(frozen=True)
class MacroAnalyticsConfig:
    """Every knob of the four steps (the defaults ARE the shipped
    definitions documented in the tables' DDL)."""

    # --- overnight pass-through -----------------------------------------
    us_index_series: dict[str, str] = field(default_factory=lambda: US_INDEX_SERIES)
    macro_daily_series: dict[str, str] = field(default_factory=lambda: MACRO_DAILY_SERIES)
    us_treasury_series: dict[str, str] = field(default_factory=lambda: US_TREASURY_SERIES)
    sge_pass_through: dict[str, tuple[str, str, str]] = field(default_factory=lambda: SGE_PASS_THROUGH)

    passthrough_headline: str = PASSTHROUGH_HEADLINE
    passthrough_drivers: tuple[str, ...] = PASSTHROUGH_DRIVERS
    passthrough_yield_drivers: tuple[str, ...] = PASSTHROUGH_YIELD_DRIVERS
    passthrough_expanding_drivers: tuple[str, ...] = PASSTHROUGH_EXPANDING_DRIVERS
    passthrough_windows: tuple[int, ...] = PASSTHROUGH_WINDOWS
    passthrough_cap_window: int = PASSTHROUGH_CAP_WINDOW
    passthrough_min_ytd: int = PASSTHROUGH_MIN_YTD

    # --- 2s10s curve lead ------------------------------------------------
    curve_lead_series: str = CURVE_LEAD_SERIES
    curve_lead_change_rows: int = CURVE_LEAD_CHANGE_ROWS
    curve_lead_horizon: int = CURVE_LEAD_HORIZON
    curve_lead_window: int = CURVE_LEAD_WINDOW
    curve_lead_cap_window: int = CURVE_LEAD_CAP_WINDOW

    # --- market daily ----------------------------------------------------
    market_daily_drivers: tuple[str, ...] = MARKET_DAILY_DRIVERS
    market_daily_yield_drivers: tuple[str, ...] = MARKET_DAILY_YIELD_DRIVERS
    rates_windows: tuple[int, ...] = RATES_WINDOWS
    commodity_window: int = COMMODITY_WINDOW
    term_spread_change_rows: int = TERM_SPREAD_CHANGE_ROWS

    # --- market regime ---------------------------------------------------
    regime_min_rows: int = REGIME_MIN_ROWS
    regime_min_pairs: int = REGIME_MIN_PAIRS
    regime_smooth_window: int = REGIME_SMOOTH_WINDOW
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR

    # --- policy events ---------------------------------------------------
    omo_7d_series_end: date = OMO_7D_SERIES_END
    event_horizons: tuple[int, ...] = EVENT_HORIZONS
    event_max_gap_days: int = EVENT_MAX_GAP_DAYS


CONFIG = MacroAnalyticsConfig()
