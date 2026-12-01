-- Debt analytics — the SOURCE frontier of one index's equity-bond
-- premium series (股债性价比): the latest date the pipeline could write a
-- premium row for the index — its latest positive index PE that also
-- carries a published 10Y CGB yield (the pipeline inner-joins the PE and
-- the treasury curve on date). The Equity-Bond Premium page compares it
-- with the series' own last row: no rows, or a last row earlier than
-- this, means the index is not built / not up to date and the page
-- offers its on-demand build button. NULL = no usable index PE on record.
-- Serves GET /api/analysis/debt/equity-premium
-- args:
--   code: value text — the index code
--   sec_type: value smallint — the 'sec_type' label code for index
    SELECT MAX(p.date)::date AS source_last_date
    FROM analysis.pe p
    JOIN stats.debt_treasury t ON t.date = p.date
    WHERE p.sec_type = {{sec_type}}
      AND p.code = {{code}}::text
      AND p.pe > 0
      AND t.cb_10y IS NOT NULL
