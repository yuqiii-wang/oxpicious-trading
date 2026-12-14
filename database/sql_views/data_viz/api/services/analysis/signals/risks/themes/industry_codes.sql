-- Signals Risks nav — the INDUSTRY scope's tree universe: the union of
-- (a) industries holding at least one positive per-member-NORMALIZED
-- stock+ETF margin balance row in analysis.margin_industry_stats (the
-- pipeline's margin fetch view's own admission — 2026-12-12
-- user-directed "in analysis signals Margin risk curves, only show
-- industry normalized") and (b) industries whose roof_floor_gap curves
-- are BUILT (analysis_signals.risk sec_type 3 risk_type 1 — the industry
-- scope carries both types since 2026-12-12, user-directed "update for
-- industry as well"; the page lists the codes its data carries).
-- Serves GET /api/analysis/signals/risks/{themes,strategy-themes}?sec_type=industry
-- args: none
    SELECT p.code,
           COALESCE(MAX(NULLIF(p.name, '')), p.code) AS name
    FROM (
        SELECT s.industry_id AS code,
               s.industry_label AS name
        FROM analysis.margin_industry_stats s
        WHERE COALESCE(s.stock_margin_balance_norm, 0)
              + COALESCE(s.etf_margin_balance_norm, 0) > 0
        UNION ALL
        SELECT v.code AS code,
               '' AS name
        FROM analysis_signals.risk v
        WHERE v.sec_type = 3
          AND v.risk_type = 1
    ) p
    GROUP BY p.code
    ORDER BY p.code
