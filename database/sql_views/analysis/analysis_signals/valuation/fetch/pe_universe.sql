-- Valuation pipeline (analysis/valuation) — the INDUSTRY scope's code
-- universe. Industry has no base stats table for CodeScope.resolve, so
-- the pipeline's admission IS its own source: every analysis.pe code of
-- the sec_type (data-defined, never a pinned list).
-- args: sec_type: value smallint
    SELECT DISTINCT p.code
    FROM analysis.pe p
    WHERE p.sec_type = {{sec_type}}
    ORDER BY p.code
