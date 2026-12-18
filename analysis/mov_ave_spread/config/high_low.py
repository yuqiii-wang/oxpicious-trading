"""Rolling N-day HIGH / LOW constants for analysis.mov_ave_spread.

analysis.mov_ave_high_low — one row per (sec_type, code, date) carrying,
for each window in HIGH_LOW_WINDOWS (20 / 60 / 120 / 252 trading days),
the window's high (its maximum intraday high) and low (its minimum
intraday low), where the close sits inside that range, and how many
trading days old the two extremes are. Internal step of the parent
mov_ave_spread pipeline (see steps/high_low.py).

Why its own table: the donchian METHOD of
analysis.mov_ave_spreads_roof_floor_estimates already stores the window
extremes, but only for the roof/floor windows {60, 120, 252, 504, 756,
1260} — the 20d window is deliberately NOT a roof/floor window
(config.roof_floor_estimate) — and the lines table's high/low_over_period
are half-window trendline anchors, not the window extremes. The N-day
high/low is its own concept and gets its own grain-(code, date) table.
"""
HIGH_LOW_TABLE = "analysis.mov_ave_high_low"
HIGH_LOW_ANALYSIS_NAME = "mov_ave_high_low"

# The windows (trading days) — the short / quarterly / semiannual / annual
# extremes. 252 is the repo's one-year trading window (every ma252 /
# trailing-252 measure), never 255.
HIGH_LOW_WINDOWS = (20, 60, 120, 252)

# DB schema (WIDE, one row per (sec_type, code, date) — the detail table's
# grain): per window W the value columns, in table order after the PK
# columns sec_type, code, date.
#   high_Wd            — the W-day high: max intraday high over the
#                        window [i-W+1, i] (the row's own bar included)
#   low_Wd             — the W-day low: min intraday low over the window
#   range_pos_Wd       — (close - low_Wd) / (high_Wd - low_Wd): 0 at the
#                        low, 1 at the high; NULL when the window is flat
#   days_since_high_Wd — trading days back to the LATEST bar whose high
#                        equals high_Wd (0 = the W-day high is this row's)
#   days_since_low_Wd  — the same on the low side
HIGH_LOW_COLUMNS = tuple(
    f"{name}_{w}d"
    for w in HIGH_LOW_WINDOWS
    for name in ("high", "low", "range_pos", "days_since_high", "days_since_low")
)

HIGH_LOW_PRICE_COLUMNS = tuple(
    c for c in HIGH_LOW_COLUMNS
    if c.startswith(("high_", "low_"))
)
HIGH_LOW_RANGE_POSITION_COLUMNS = tuple(
    c for c in HIGH_LOW_COLUMNS if c.startswith("range_pos_")
)
HIGH_LOW_DAYS_COLUMNS = tuple(
    c for c in HIGH_LOW_COLUMNS
    if c.startswith(("days_since_high_", "days_since_low_"))
)


def high_low_window_columns(w: int) -> tuple:
    """The five value column names of one window W."""
    return (
        f"high_{w}d", f"low_{w}d", f"range_pos_{w}d",
        f"days_since_high_{w}d", f"days_since_low_{w}d",
    )


HIGH_LOW_DESCRIPTION = (
    "Rolling N-day highs / lows (WIDE format): one row per (sec_type, "
    "code, date) with, for period ∈ {20, 60, 120, 252} trading days, the "
    "window's maximum intraday high (high_Wd), minimum intraday low "
    "(low_Wd), the close's position inside that range (range_pos_Wd = "
    "(close − low) / (high − low); 0 at the low, 1 at the high, NULL on a "
    "flat window) and the trading days back to the LATEST bar that set "
    "each extreme (days_since_high_Wd / days_since_low_Wd; 0 = the row's "
    "own bar is the W-day high / low — a new W-day extreme). The window "
    "is the strictly-causal [date − W + 1, date] in trading-day rows and "
    "a value exists ONLY once the window is FULL of valid bars: high_20d "
    "first appears on a code's 20th bar, high_252d on its 252nd (earlier "
    "rows are NULL — no partial windows); a bar with a NULL, zero-stub "
    "(high = low = 0) or inverted (high < low) extreme is not valid, so a "
    "window holding one is NULL. Source: the same DataFrame as "
    "the mov_ave_spread parent pipeline (no second DB round-trip). "
    "sec_type ∈ {etf, index, stock, industry, macro}."
)
