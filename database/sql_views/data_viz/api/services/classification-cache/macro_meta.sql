-- ONE classification row per macro series from stats.macro_classification
-- (the macro nav tree's shared meta source, TTL-cached in-process — the
-- classification only moves when builds.classification runs). Display
-- order = sort_order (derived from the static JSON's declaration order in
-- database/sec_statics/macro_classification.json). Serves
-- listMacroClassificationMetaRows / GET /api/macro/themes.
-- args: none
    SELECT code,
           name,
           sector_id,
           sector_label,
           industry_id,
           industry_label,
           industry_slug,
           is_industry_not_strategy,
           macro_source,
           unit,
           sort_order,
           first_date::text AS first_date,
           last_date::text  AS last_date,
           n_days
    FROM stats.macro_classification
    WHERE is_active = TRUE
    ORDER BY sort_order, code
