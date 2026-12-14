-- margins industry-stocks build — the incremental history fetch: the
-- member codes' rz_* rows scoped to the widened window dates (targets
-- ± INTERP_FETCH_EXPAND_DAYS so the positional interpolation has
-- anchors). The rongzi columns only — rongqin intentionally excluded
-- per spec.
-- args:
--   src_table: fragment — the margin source table
--       (stats.stock_liquidity_margin)
--   dates: value date[] — the widened-window dates to fetch
--   codes: value text[] — the composition-union member codes

        SELECT code, date, rz_balance, rz_buy
        FROM {{src_table}}
        WHERE date = ANY({{dates}}::date[])
          AND code = ANY({{codes}}::text[])
        ORDER BY code, date
