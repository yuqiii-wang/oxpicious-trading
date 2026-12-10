-- Portfolio debt-curve tree rows — the ChinaBond curves of ONE category
-- scope (the debt side has no sec_classification row; the service builds
-- the L1 sector → L2 curve-family tree from these rows, and the page's
-- Tenor chip row expands a curve into its `<curve>_<tenor>` codes).
-- Serves GET /api/strategy/portfolio/nav (sec_type=debt).
-- args:
--   category: value int|null — 0 = treasury (RATES), 1 = credit (CREDIT),
--             null = all curves
  SELECT dc.code,
         dc.name,
         dc.sector_id,
         dc.industry_id
  FROM static.debt_classification dc
  WHERE ({{category}}::int IS NULL
         OR ({{category}}::int = 0 AND dc.sector_id = 'RATES')
         OR ({{category}}::int = 1 AND dc.sector_id = 'CREDIT'))
  ORDER BY dc.code
