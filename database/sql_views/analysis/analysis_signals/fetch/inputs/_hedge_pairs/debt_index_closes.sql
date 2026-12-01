-- The hedge_pairs DEBT mode's EQUITY-leg closes — the broad-market
-- flagship indices' daily close (stats.index_basic_stats, clean rows
-- only — the market_closes convention). One row per (index, date); the
-- index curve is leg A of every debt pair '<index>~<curve>_<tenor>'.
-- args:
--   index_stats_table: fragment — stats.index_basic_stats
--   codes: value text[] — the debt universe's equity legs
        SELECT code,
               extract(epoch from date)::float8 AS date,
               close::float8 AS price
        FROM {{index_stats_table}}
        WHERE code = ANY({{codes}}::text[])
          AND close IS NOT NULL
          AND COALESCE(is_ohl_estimated, FALSE) = FALSE
        ORDER BY code, date ASC
