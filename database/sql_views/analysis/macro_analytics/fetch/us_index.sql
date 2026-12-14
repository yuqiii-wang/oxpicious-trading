-- Macro analytics pipeline (analysis.macro_analytics) — the US index
-- session closes (stats.us_index; each row carries its US TRADE DATE and
-- closes in the Beijing early morning of the next calendar day — the
-- overnight window rule). S&P 500, NASDAQ and the dollar index.
-- args:
--   codes — text[] — the stats.us_index series codes to read
    SELECT u.code,
           extract(epoch from u.date)::float8 AS date_epoch,
           u.close::float8 AS close
    FROM stats.us_index u
    WHERE u.code = ANY({{codes}}::text[])
      AND u.close IS NOT NULL
    ORDER BY u.date
