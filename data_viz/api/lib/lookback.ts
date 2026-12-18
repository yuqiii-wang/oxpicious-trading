/**
 * The house LOOKBACK CAP for history-counted statistics (2026-12-15,
 * user-directed: percentile / rank-vs-history / percentage-change
 * counts look back at most 5 years by default). Mirror of
 * `_common/lookback.py` (MAX_LOOKBACK): rows = 5 x 252 = 1260 trading
 * rows; calendar days = 5 x 365.25 = 1826. Read-time cards bound the
 * history they pool with these.
 */
export const MAX_LOOKBACK_YEARS = 5;
export const MAX_LOOKBACK_ROWS = 5 * 252;
export const MAX_LOOKBACK_DAYS = 1826;
