-- The classification nav's debt-EQUITY scope: the broad-market FLAGSHIP
-- indices — the repo's benchmark_broadmarket tag (stats.sec_index_tags
-- industry_id, 宽基基准: 上证指数 / 上证50 / 沪深300 / 科创50 / 深证成指 /
-- 创业板指) —
-- with their display names off stats.sec_classification. The Equity-Bond
-- Premium and the Stock-Bond See-Saw pages enable ONLY these index items
-- in their nav trees (every other index chip renders disabled). A
-- CONSUMER's slice, never a run scope: the pipeline builds both per-index
-- tables for EVERY index; this is the same tag the hedge_pairs DEBT
-- mode's equity-leg universe resolves from (analysis_signals HP_DEBT_FLAGSHIP_TAG).
-- Serves GET /api/analysis/debt/themes/broad-market-flagships
-- args: none
    SELECT t.code,
           COALESCE(MAX(c.name), '') AS name
    FROM stats.sec_index_tags t
    LEFT JOIN stats.sec_classification c
           ON c.code = t.code
          AND c.type = 'index'
    WHERE t.industry_id = 'benchmark_broadmarket'
    GROUP BY t.code
    ORDER BY t.code
