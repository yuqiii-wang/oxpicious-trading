-- Portfolio nav tree rows — the classified members of ONE (mode, category)
-- scope joined to their stats.sec_classification rows (both dimensions:
-- is_industry_not_strategy TRUE feeds the LEFT sector→industry tree, FALSE
-- feeds the RIGHT strategy→theme tree — the shared tree builders split on
-- the flag). The Portfolio scope has NO sec_type axis: 'all' spans every
-- equity member of the category (debt rows match no sec_classification row
-- by construction; the service appends the ChinaBond curve tree from
-- static.debt_classification for the debt-bearing categories).
-- Serves GET /api/strategy/portfolio/nav.
-- args:
--   mode: value int — the portfolio_mode code (0 singleton)
--   sec_type: value text — 'all' (the Portfolio scope's only value) or one
--             of 'index' | 'etf' | 'stock'
--   category: value int|null — the portfolio_category code, null = all
  SELECT pc.sec_type,
         pc.code,
         max(c.name)                                        AS name,
         max(c.sector_id)                                   AS sector_id,
         max(c.sector_label)                                AS sector_label,
         max(c.industry_id)                                 AS industry_id,
         max(c.industry_label)                              AS industry_label,
         max(c.industry_slug)                               AS industry_slug,
         bool_or(c.is_industry_not_strategy)                AS is_industry_not_strategy,
         max(c.exchange)                                    AS exchange
  FROM strategy.portfolio_classification pc
  JOIN stats.sec_classification c
    ON c.code = pc.code AND c.type = pc.sec_type
  WHERE pc.mode = {{mode}}
    AND ({{sec_type}}::text = 'all' OR pc.sec_type = {{sec_type}})
    AND ({{category}}::int IS NULL OR pc.category = {{category}})
    AND c.sector_id IS NOT NULL
    AND c.industry_id IS NOT NULL
  GROUP BY pc.sec_type, pc.code, c.is_industry_not_strategy
