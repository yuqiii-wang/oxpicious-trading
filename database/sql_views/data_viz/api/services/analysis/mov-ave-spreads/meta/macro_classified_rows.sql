-- MA-Spread macro classification rows — stats.macro_classification rows
-- for a caller-supplied macro code universe (the codes that have ma-spread
-- rows). The macro tree source (the sec_classification counterpart — macro
-- codes carry no sec_classification rows): is_industry_not_strategy is
-- always TRUE (no strategy column), sort_order preserves the static
-- JSON's declaration order. Shared by the macro branch of
-- listMovAveSpreadThemes.
-- Serves GET /api/analysis/mov-ave-spread/themes?sec_type=macro.
-- args:
--   codes: value text[] — the codes with ma-spread rows (the summary
--          table's macro universe)
    SELECT code,
           name,
           sector_id,
           sector_label,
           industry_id,
           industry_label,
           industry_slug,
           TRUE AS is_industry_not_strategy
    FROM stats.macro_classification
    WHERE code = ANY({{codes}}::text[])
    ORDER BY sort_order, code
