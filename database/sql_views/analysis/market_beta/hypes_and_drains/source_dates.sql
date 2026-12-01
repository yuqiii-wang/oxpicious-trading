-- Hypes & drains step — the guard's source date axis: every date with a
-- broad-market trading_amt industry_attributions row carrying the daily
-- non-this-industry price (the find_missing_dates `src` set). The
-- incremental mode uses it to (a) extend a refresh set FORWARD — a
-- ranking is a trailing-window (<= 504 trading days) function of the
-- daily rows before it, so a changed row at date E also changes every
-- ranking up to 504 trading days after E — and (b) recognise a target
-- set that already covers the whole axis (then a plain truncate + one
-- COPY is the same rows, without an 8M-row purge).
-- args: none
    SELECT DISTINCT ia.date
    FROM analysis.industry_attributions ia
    JOIN stats.sec_index_tags sit ON sit.code = ia.benchmark_code
    WHERE sit.is_broad_market = TRUE
      AND ia.attribution_type = 'trading_amt'
      AND ia.benchmark_non_this_industry_price IS NOT NULL
