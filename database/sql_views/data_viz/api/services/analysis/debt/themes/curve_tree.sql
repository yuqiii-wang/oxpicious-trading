-- The classification nav's debt-mode tree: every classified ChinaBond
-- yield curve as one row — L1 risk class (利率债 / 信用债) → L2 curve
-- family (国债 / 中短期票据 / 城投债 / 二级资本债 / 同业存单) → the curve
-- as the L3 item — in display order (the treasury curve first, then
-- family order and rating high → low). The service groups the rows into
-- the tree (buildSectorThemesFromRows). Serves GET /api/analysis/debt/themes.
-- args: none
    SELECT k.code,
           k.name,
           k.sector_id,
           k.sector_label,
           k.industry_id,
           k.industry_label,
           k.industry_slug,
           k.is_industry_not_strategy
    FROM static.debt_classification k
    ORDER BY k.credit_curve NULLS FIRST
