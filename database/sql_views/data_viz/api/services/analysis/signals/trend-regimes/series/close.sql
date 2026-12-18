-- Trends & Regimes — the security's FULL daily close series for the day
-- states chart's close lane, read off the sec_type's own bars source
-- (every session, not just the day-state rows — the price context behind
-- the states; read-only join, no new storage). The equity sec_types read
-- the raw close column; the industry composite reads the pool-'all'
-- slice's rebased composite mean close (stats.industry_basic_stats).
-- Serves GET /api/analysis/signals/trend-regimes/series
-- args:
--   codes:       value text[] — the security's STORED code forms (a
--                stock's bare pick = its suffix variants; etf / index /
--                industry keys are one form)
--   bars_table:  fragment — CLOSE_SOURCE[secType]'s bars source
--                (stats.*_basic_stats)
--   code_expr:   fragment — that source's key column (b.code / the
--                industry composite's b.industry_id)
--   close_expr:  fragment — that source's close column (b.close /
--                b.mean_close)
--   scope_where: fragment — the source's extra row filter ('TRUE' or the
--                pool-'all' slice)
    SELECT b.date,
           {{close_expr}} AS close
    FROM {{bars_table}} b
    WHERE {{code_expr}} = ANY({{codes}}::text[])
      AND {{scope_where}}
      AND {{close_expr}} IS NOT NULL
    ORDER BY b.date ASC
