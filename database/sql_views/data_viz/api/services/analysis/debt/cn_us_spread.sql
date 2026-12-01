-- Debt analytics — the CN-US treasury yield spread (中美利差) panel per
-- trading day: the matched CGB / US Treasury yields at 2Y / 5Y / 10Y /
-- 30Y and the CGB−UST spreads (percentage points). Rows exist only where
-- BOTH curves are published (the US side rides the US banking-day
-- calendar). The UI slices via dataZoom — the whole history is served.
-- Serves GET /api/analysis/debt/cn-us-spread
-- args: none
    SELECT s.date,
           s.cb_2y,
           s.cb_5y,
           s.cb_10y,
           s.cb_30y,
           s.us_2y,
           s.us_5y,
           s.us_10y,
           s.us_30y,
           s.spread_2y,
           s.spread_5y,
           s.spread_10y,
           s.spread_30y
    FROM analysis.debt_cn_us_spread s
    ORDER BY s.date ASC
