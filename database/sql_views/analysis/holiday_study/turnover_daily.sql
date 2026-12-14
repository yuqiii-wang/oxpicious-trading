-- Holiday / weekend study pipeline (analysis.holiday_study) — the run
-- scope's TOTAL trading amount per session, from the sec_type's
-- trading-amount table (a fragment arg from the pipeline config: the
-- *_liquidity_margin table for etf / stock, the bars table itself for
-- index). Read from the look-back start onward so the prior-20-session
-- mean that the earliest candidate's amt_vs_ma20 divides by is complete.
-- Executed by analysis/holiday_study/fetch.py (HolidayStudySources
-- .fetch_turnover).
-- args: amt_table: fragment — SEC_TYPE_SOURCES[sec_type].amt_table
--       codes: value text[] — the run's code scope
--       lo: value date — earliest session whose turnover is read
    SELECT a.date,
           extract(epoch from a.date)::float8 AS date_epoch,
           sum(a.trading_amount)::float8 AS turnover
    FROM {{amt_table}} a
    WHERE a.code = ANY({{codes}}::text[])
      AND a.date >= {{lo}}::date
      AND a.trading_amount IS NOT NULL
    GROUP BY a.date
    ORDER BY a.date
