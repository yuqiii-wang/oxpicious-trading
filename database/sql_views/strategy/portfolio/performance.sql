-- Portfolio performance — the ordered list behind the Portfolio tab: the
-- ACTIVE baseline runs of ONE (mode, sec_type, category [+ industry /
-- strategy / strategy_name / exchange] scope), ranked by the composite
--   0.5 · percent_rank(total_pnl) + 0.5 · (1 − percent_rank(risk_score))
-- computed OVER THE FILTERED PEER GROUP (higher PnL better, LOWER risk
-- better). When no strategy_name filter is set the list dedupes to the
-- BEST-COMPOSITE run per code (a code with several family runs shows
-- once); with an explicit strategy_name the PK leaves ≤1 run per code
-- anyway, so the same dedupe keeps every row.
-- No CASE anywhere: names come from the identity joins (equity via
-- sec_classification on (code, type), debt via the latest debt_identity
-- row — a debt code matches no sec_classification row by construction).
-- Serves GET /api/strategy/portfolio/performance.
-- args:
--   mode: value int — the portfolio_mode code (0 singleton)
--   sec_type: value text — 'all' | 'index' | 'etf' | 'stock' | 'debt'
--             ('all' = the whole portfolio scope — the composite ranks over
--             the merged universe; the Portfolio nav has no sec_type axis)
--   category: value int|null — portfolio_category code, null = all
--   strategy_name: value text|null — one family's runs, null = best per code
--   sector_id: value text|null — LEFT column L1 pick (an equity sector of
--             the industry dim, or a debt curve sector RATES / CREDIT)
--   industry_slug: value text|null — LEFT column L2 pick (equity industry
--             slug or curve family slug)
--   strategy_sector: value text|null — RIGHT column L1 pick (strategy dim)
--   theme_slug: value text|null — RIGHT column L2 pick
--   watched_only: value bool|null — true = the Portfolio page's Watch List
--             Selected mode: the peer group IS the watch list (only
--             strategy.watch_list codes rank, and the composite / rank
--             percentiles are computed over that watched set alone)
WITH scoped AS (
    SELECT pf.seq_id,
           pf.sec_type,
           pf.code,
           pf.strategy_name,
           pf.total_pnl,
           pf.return_pct,
           pf.risk_score,
           pf.risk_grade,
           pf.n_trades,
           pf.run_start_date,
           pf.run_end_date,
           pf.as_of,
           pc.category,
           EXISTS (SELECT 1 FROM strategy.watch_list wl
                   WHERE wl.sec_type = pf.sec_type AND wl.code = pf.code) AS watched
    FROM strategy.portfolio_performance pf
    JOIN strategy.portfolio_classification pc
      ON pc.mode = pf.mode AND pc.sec_type = pf.sec_type AND pc.code = pf.code
    WHERE pf.mode = {{mode}}
      AND ({{sec_type}}::text = 'all' OR pf.sec_type = {{sec_type}})
      AND ({{category}}::int IS NULL OR pc.category = {{category}})
      AND ({{strategy_name}}::text IS NULL OR pf.strategy_name = {{strategy_name}})
      -- LEFT column L1 pick: an equity sector (industry dim) OR a debt
      -- curve sector (国债 RATES / 信用债 CREDIT — the debt branch of the
      -- merged All-scope tree). A pick admits ONLY rows of that branch:
      -- the two EXISTS arms are disjoint by construction (a debt code
      -- matches no sec_classification row; an equity code matches no
      -- debt_classification curve).
      AND ({{sector_id}}::text IS NULL OR EXISTS (
          SELECT 1 FROM stats.sec_classification c2
          WHERE c2.code = pf.code AND c2.type = pf.sec_type
            AND c2.is_industry_not_strategy
            AND c2.sector_id = {{sector_id}}
      ) OR EXISTS (
          SELECT 1 FROM static.debt_classification dc1
          WHERE dc1.code = regexp_replace(pf.code, '_[^_]+$', '')
            AND dc1.sector_id = {{sector_id}}
      ))
      -- LEFT column L2 pick: an equity industry slug OR a curve family
      -- slug (CGB / MTN / LGFV / T2 / NCD — the curve key strips the LAST
      -- underscore segment: a debt code is <curve>_<tenor> where the
      -- curve itself may carry underscores).
      AND ({{industry_slug}}::text IS NULL OR EXISTS (
          SELECT 1 FROM stats.sec_classification c4
          WHERE c4.code = pf.code AND c4.type = pf.sec_type
            AND c4.is_industry_not_strategy
            AND c4.industry_slug = {{industry_slug}}
      ) OR EXISTS (
          SELECT 1 FROM static.debt_classification dc2
          WHERE dc2.code = regexp_replace(pf.code, '_[^_]+$', '')
            AND lower(dc2.industry_id) = {{industry_slug}}
      ))
      -- RIGHT column picks: the strategy dimension (equity members only —
      -- a debt code matches no sec_classification row, so an active
      -- strategy pick drops the debt rows, whose tree column is empty).
      AND ({{strategy_sector}}::text IS NULL OR EXISTS (
          SELECT 1 FROM stats.sec_classification c3
          WHERE c3.code = pf.code AND c3.type = pf.sec_type
            AND NOT c3.is_industry_not_strategy
            AND c3.sector_id = {{strategy_sector}}
            AND ({{theme_slug}}::text IS NULL OR c3.industry_slug = {{theme_slug}})
      ))
),
-- The Watch List Selected mode's gate (no CASE): watched_only=true keeps
-- only the ticked codes, so every percentile below ranks over the watch
-- list alone; NULL/false = the whole filtered scope (All mode).
peers AS (
    SELECT * FROM scoped
    WHERE ({{watched_only}}::bool IS NOT TRUE OR watched)
),
scored AS (
    SELECT s.*,
           percent_rank() OVER (ORDER BY s.total_pnl NULLS LAST)  AS pnl_pct,
           percent_rank() OVER (ORDER BY s.risk_score NULLS LAST) AS risk_pct
    FROM peers s
),
ranked AS (
    SELECT x.*,
           0.5 * COALESCE(x.pnl_pct, 0) + 0.5 * (1 - COALESCE(x.risk_pct, 0.5)) AS composite
    FROM scored x
),
best AS (
    SELECT r.*,
           row_number() OVER (PARTITION BY r.code
                              ORDER BY r.composite DESC, r.seq_id DESC) AS rn
    FROM ranked r
)
SELECT row_number() OVER (ORDER BY b.composite DESC, b.code) AS rank,
       b.seq_id,
       b.sec_type,
       b.code,
       b.strategy_name,
       b.category,
       b.total_pnl,
       b.return_pct,
       b.risk_score,
       b.risk_grade,
       b.n_trades,
       b.run_start_date,
       b.run_end_date,
       b.as_of,
       b.composite,
       b.watched,
       COALESCE(cls.name, debt_i.name, dc.name) AS name,
       cls_lab.sector_label,
       cls_lab.industry_label
FROM (SELECT * FROM best WHERE rn = 1) b
LEFT JOIN LATERAL (
    -- ONE display name per code: sec_classification is one row per
    -- (code, parent_index_code) — the lateral pins the join 1:1
    SELECT c.name
    FROM stats.sec_classification c
    WHERE c.code = b.code AND c.type = b.sec_type
    ORDER BY c.name
    LIMIT 1
) cls ON TRUE
LEFT JOIN LATERAL (
    -- The PRIMARY industry/theme label (user-directed 2026-12-10 "show
    -- industry to its primary industry/theme, not just -"): the industry
    -- dimension's row when the security carries one, else its strategy
    -- dimension (theme) row — a 红利/宽基-classified ETF/index shows its
    -- theme label instead of "-". ORDER BY the dim flag DESC (TRUE sorts
    -- first) = industry dim preferred, strategy dim the fallback; equity
    -- rows only (a debt code matches nothing and stays NULL).
    SELECT c.sector_label, c.industry_label
    FROM stats.sec_classification c
    WHERE c.code = b.code AND c.type = b.sec_type
    ORDER BY c.is_industry_not_strategy DESC, c.name
    LIMIT 1
) cls_lab ON TRUE
LEFT JOIN LATERAL (
    SELECT d.name
    FROM stats.debt_identity d
    WHERE d.code = b.code
    ORDER BY d.date DESC
    LIMIT 1
) debt_i ON TRUE
LEFT JOIN LATERAL (
    -- the curve-level registry name (a debt row's code is
    -- <curve>_<tenor>; its curve key strips the LAST segment)
    SELECT dc.name
    FROM static.debt_classification dc
    WHERE dc.code = regexp_replace(b.code, '_[^_]+$', '')
) dc ON TRUE
ORDER BY b.composite DESC, b.code
