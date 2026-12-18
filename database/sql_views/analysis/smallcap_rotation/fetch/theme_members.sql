-- Small-cap rotation — the 中小盘 strategy theme's active INDEX members
-- (the composite's membership, resolved at run time — never a stored
-- code list). Dummies excluded.
-- args:
--   industry_id: value text — config.THEME_INDUSTRY_ID
    SELECT DISTINCT sc.code
    FROM stats.sec_classification sc
    WHERE sc.type = 'index'
      AND sc.is_active = TRUE
      AND sc.is_industry_not_strategy = FALSE
      AND sc.industry_id = {{industry_id}}
      AND NOT COALESCE(sc.is_dummy, FALSE)
