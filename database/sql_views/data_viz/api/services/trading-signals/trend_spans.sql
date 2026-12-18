-- ONE (sec_type, code)'s TREND spans: contiguous same-trend runs over
-- analysis.trend_days (gaps-and-islands in SQL — the store is small and
-- always fresh), default window the last 3 years. The shared
-- CodeTrendChart's Trend toggle shades the spans per trend; trend is
-- decoded from the label code back to the label the UI speaks.
-- rank_pct — the span's continuation-period percentile WITHIN the code's
-- own spans of the SAME phase in the window (cume_dist over span_days:
-- the share of same-phase spans at-or-below this span's length; ties ride
-- together). The MaSpread Trend section's second row filters the shades
-- on it: 20% top = rank_pct >= 0.8 (the longest continuation periods),
-- 80% regular = rank_pct < 0.8, 100% all = unfiltered (default).
-- Serves GET /api/live-data/trading-signals/trend-spans.
-- args:
--   sec_type_code: value int — LABEL_CODE.sec_type[secType]
--   codes: value text[] — the code's STORED forms (a stock's bare pick +
--     its exchange-suffix variants; an etf / index code is itself),
--     matched with = ANY(...)
--   window_days: value int — the clamped look-back window (90..1826, the
--     5y lookback cap)
--   trend_decode: fragment — labelDecodeSql("trend", "trend")
WITH d AS (
       SELECT date, trend,
              -- group-change flag (gaps-and-islands): true when the trend
              -- differs from the previous row (the first row's NULL lag is
              -- DISTINCT → 1 — trend itself is NOT NULL)
              (trend IS DISTINCT FROM lag(trend) OVER (ORDER BY date))::int AS ch
       FROM analysis.trend_days
       WHERE sec_type = {{sec_type_code}} AND code = ANY({{codes}}::text[])
         AND date >= CURRENT_DATE - make_interval(days => {{window_days}})
     ), g AS (
       SELECT trend, date,
              sum(ch) OVER (ORDER BY date) AS grp
       FROM d
     ), s AS (
       SELECT {{trend_decode}} AS trend,
              min(date) AS start_date,
              max(date) AS end_date,
              count(*)::int AS span_days
       FROM g
       GROUP BY trend, grp
     )
     SELECT trend,
            to_char(start_date, 'YYYY-MM-DD') AS start_date,
            to_char(end_date, 'YYYY-MM-DD') AS end_date,
            span_days,
            cume_dist() OVER (PARTITION BY trend ORDER BY span_days) AS rank_pct
     FROM s
     ORDER BY trend, start_date
