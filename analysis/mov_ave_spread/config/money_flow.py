"""Money-flow indicator constants for analysis.mov_ave_spread.

analysis.mov_ave_money_flow — the four volume-weighted money-flow
indicators (rolling / month-anchored VWAP, the Money Flow Index, the
Chaikin Money Flow, the Accumulation/Distribution money flow volume +
Chaikin oscillator) computed from the SAME source frame the parent
pipeline already loaded. Internal step of the parent mov_ave_spread
pipeline (see steps/money_flow.py). One row per source row.

Volume = the house ``trading_amount`` (成交额, yuan). What each
indicator needs of the OHLCV inputs — and what a row carries — is the
``input_mode`` column (its 'ohlcv_input' label domain):
  VWAP, MFI   turnover; the typical price falls back to the close where
              the range is not published (synthesized bars: H = L = C,
              the formula's OWN value there)  -> modes 0 and 1
  CMF, A/D    turnover + the published high/low — NOT computable on
              modes 1-3 (their whole content is the close's position
              inside the day's range)             -> mode 0 only

WINDOWS ARE COUNTED IN VALID ROWS: every rolling value is computed over
the last N rows that carry the indicator's inputs — a row missing them
(a suspended day, an unrecorded turnover, a synthesized bar) neither
counts toward N nor enters the sums, so an interior gap widens the
window's calendar span instead of NULLing the N rows after it (the
measured alternative: a strict last-N-calendar-rows rule would NULL
10.3% of all ETF rows for the VWAP/MFI windows — 37,704 interior
no-turnover rows across 543 codes, 2026-12-07). The value ON such a row
is NULL; so is every row of a code's warm-up (its first N valid rows).
"""
from _common.labels import OHLCV_INPUT_CODE

MONEY_FLOW_TABLE = "analysis.mov_ave_money_flow"
MONEY_FLOW_ANALYSIS_NAME = "mov_ave_money_flow"

MONEY_FLOW_DESCRIPTION = (
    "Money-flow indicators (ETF + Index + Stock + Industry + Macro): the "
    "rolling 20/60-row and month-anchored VWAP with its volume-weighted "
    "sigma band, the Money Flow Index (6/10/14/20), the Chaikin Money "
    "Flow (10/20/50) and the Accumulation/Distribution money flow volume "
    "+ Chaikin oscillator, per (sec_type, code, date). Volume = "
    "trading_amount (成交额); VWAP / MFI need turnover only, CMF / A-D "
    "also the published high/low (input_mode says which a row carries). "
    "Windows are counted in valid rows (a row without the indicator's "
    "inputs is skipped, not NULLing the rows after it). Source: same "
    "DataFrame as the mov_ave_spread parent pipeline (no second DB "
    "round-trip)."
)

# The input_mode code of each label ('ohlcv_input' domain):
# 0 ohlcv / 1 close_volume / 2 ohlc_only / 3 close_only.
MONEY_FLOW_INPUT_MODE = dict(OHLCV_INPUT_CODE)

# --- VWAP -------------------------------------------------------------------
MONEY_FLOW_VWAP_SD_WINDOW = 20   # the window whose sigma band is stored
MONEY_FLOW_VWAP_COLUMNS = (
    "vwap_20",
    "vwap_60",
    "vwap_month",
    "vwap_20_sd",
    "vwap_20_dev",
)
# Rolling VWAP windows (rows); the sigma band rides the first of them.
MONEY_FLOW_VWAP_ROLLING_WINDOWS = (20, 60)

# --- MFI --------------------------------------------------------------------
MONEY_FLOW_MFI_WINDOWS = (6, 10, 14, 20)
MONEY_FLOW_MFI_COLUMNS = tuple(f"mfi_{w}" for w in MONEY_FLOW_MFI_WINDOWS)

# --- Chaikin Money Flow -----------------------------------------------------
MONEY_FLOW_CMF_WINDOWS = (10, 20, 50)
MONEY_FLOW_CMF_COLUMNS = tuple(f"cmf_{w}" for w in MONEY_FLOW_CMF_WINDOWS)

# --- A/D --------------------------------------------------------------------
MONEY_FLOW_AD_COLUMNS = ("ad_mfv", "ad_osc")
# The Chaikin oscillator's EMA spans of the A/D line.
MONEY_FLOW_AD_OSC_FAST = 3
MONEY_FLOW_AD_OSC_SLOW = 10

# --- Overflow-guard bounds (mirror the CREATE TABLE precisions) -------------
# NUMERIC(18,6)  -> |value| < 10^12 after rounding to 6 dp (price units).
MONEY_FLOW_PRICE_MAX_ABS = 10**12
# NUMERIC(24,6)  -> |value| < 10^18 (yuan: the A/D increments / oscillator).
MONEY_FLOW_AMOUNT_MAX_ABS = 10**18
# The MFI / CMF / sigma-extension columns are NUMERIC(10,6): the shared
# NUMERIC_MAX_ABS default.

# All output column names in the order they appear in the table — the
# shapes of MONEY_FLOW_COLUMNS and the CREATE TABLE in
# database/sql/analysis/mov_ave_spreads/mov_ave_money_flow.sql must stay
# in sync.
MONEY_FLOW_COLUMNS = (
    ("sec_type", "code", "date", "input_mode")
    + MONEY_FLOW_VWAP_COLUMNS
    + MONEY_FLOW_MFI_COLUMNS
    + MONEY_FLOW_AD_COLUMNS[:1]
    + MONEY_FLOW_CMF_COLUMNS
    + MONEY_FLOW_AD_COLUMNS[1:]
)
