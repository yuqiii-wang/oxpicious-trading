-- The macro classification leaf's live coverage: MIN/MAX/COUNT of the
-- observation dates per series code over stats.v_macro_series_identity —
-- the macro universe's ONE identity view (every backing table is already
-- unioned there: the global macro daily identity, the US headline indices,
-- the US Treasury curve as 'ust', the US overnight rates as
-- 'sofr' / 'iorb', and the CN macro series through
-- stats.v_cn_macro_series). The build joins this to the static JSON items
-- and refreshes first_date / last_date / n_days / is_active on
-- stats.macro_classification (is_active is the build's own trailing-365d
-- test on last_date).
-- Serves builds/classification/sector_industry/macro.
-- args: none
    SELECT code,
           MIN(date)::text AS first_date,
           MAX(date)::text AS last_date,
           COUNT(*)        AS n_days
    FROM stats.v_macro_series_identity
    GROUP BY code
