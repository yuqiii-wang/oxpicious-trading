-- One row per (date, credit_curve, tenor) DAILY MOVE of the credit-curve
-- legs the debt news build watches (stats.debt_credit_curve, LONG
-- grain): the yield value and its day-over-day change in bp, plus each
-- leg's first stored day (is_first — a level baseline, not a move).
-- serves: builds.text.debt_news (the big-move detection plan).
-- args:
--   curve_codes: value int[] — the credit_curve label codes to watch
--   tenor_code: value int — the bond_tenor label code of the leg (17 = 1y)
SELECT date, credit_curve, tenor, yield_pct AS v, dbp, is_first FROM (
    SELECT date, credit_curve, tenor, yield_pct,
           (yield_pct - lag(yield_pct) OVER (
               PARTITION BY credit_curve, tenor ORDER BY date)) * 100 AS dbp,
           (lag(yield_pct) OVER (
               PARTITION BY credit_curve, tenor ORDER BY date) IS NULL) AS is_first
    FROM stats.debt_credit_curve
    WHERE credit_curve = ANY({{curve_codes}}::int[])
      AND tenor = {{tenor_code}}::int
      AND yield_pct IS NOT NULL) s
ORDER BY date, credit_curve
