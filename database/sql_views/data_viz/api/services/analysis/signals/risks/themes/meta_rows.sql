-- Signals Risks nav meta rows — the risk-bearing universe of one
-- sec_type (etf / index / stock) joined with stats.sec_classification.
-- Deduplicates active codes first and uses UNION ALL arms gated on
-- sec_type (avoiding OR-EXISTS subplans so Postgres prunes the inactive
-- arms). Cached per sec_type for the shared 10-min TTL.
-- The equity scopes' risk types are 1 roof_floor_gap + 2
-- roof_floor_gap_risk (2026-12-12 — the Roof/Floor Gaps rules: the
-- range position and its risk verdict, ONE ma-spread source, computed
-- for the same codes), so the arms gate on the BUILT CURVES
-- (analysis_signals.risk risk_type 1 — the page lists the codes its
-- data carries; a code outside the nightly scope gains its tree row
-- when its curve is built, and runs on demand via the page's ad-hoc
-- button; the verdict type rides the same codes as the position type,
-- so the type-1 gate admits both).
-- Serves GET /api/analysis/signals/risks/{themes,strategy-themes}
-- args:
--   sec_type:  value smallint — 0 etf / 1 index / 2 stock
--   meta_type: value text — 'etf' / 'index' / 'stock'
    WITH active_codes AS (
        SELECT DISTINCT m.code
        FROM stats.sec_classification m
        WHERE m.type = {{meta_type}}::text
          AND m.is_active = TRUE
    ),
    risk_codes AS (
        SELECT a.code
        FROM active_codes a
        WHERE {{sec_type}}::smallint = 0
          AND EXISTS (
              SELECT 1 FROM analysis_signals.risk s
              WHERE s.code = a.code
                AND s.sec_type = 0
                AND s.risk_type = 1)
        UNION ALL
        SELECT a.code
        FROM active_codes a
        WHERE {{sec_type}}::smallint = 1
          AND EXISTS (
              SELECT 1 FROM analysis_signals.risk s
              WHERE s.code = a.code
                AND s.sec_type = 1
                AND s.risk_type = 1)
        UNION ALL
        SELECT a.code
        FROM active_codes a
        WHERE {{sec_type}}::smallint = 2
          AND EXISTS (
              SELECT 1 FROM analysis_signals.risk s
              WHERE s.code = a.code
                AND s.sec_type = 2
                AND s.risk_type = 1)
    )
    SELECT
        m.code,
        COALESCE(m.name, '')                        AS name,
        COALESCE(m.sector_id,       'OTHER')        AS sector_id,
        COALESCE(m.sector_label,    '其他')         AS sector_label,
        COALESCE(m.industry_id,     'OTHER')        AS industry_id,
        COALESCE(m.industry_label,  '未分类')       AS industry_label,
        COALESCE(m.industry_slug,   'other')        AS industry_slug,
        COALESCE(m.is_industry_not_strategy, TRUE)  AS is_industry_not_strategy,
        COALESCE(m.exchange, '')                    AS exchange
    FROM risk_codes c
    JOIN stats.sec_classification m
      ON m.code = c.code
     AND m.type = {{meta_type}}::text
     AND m.is_active = TRUE
