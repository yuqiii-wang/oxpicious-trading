-- Debt analytics — the roof/floor REGISTRY (analysis.debt_roof_floor_
-- lines' series axis): every (curve, tenor) series the roof/floor stack
-- builds — the treasury curve at every published bond tenor + the 12
-- ChinaBond credit curves at every published tenor (derived from the
-- sources, never a pinned list), with
-- the curve's display name + family off its classification row. The
-- SHORT-TERM MOVEMENTS page's nav scope (which L3 curve chips are
-- enabled) + the nav's TENOR next-level row (the Short-Term Movs curve
-- signal panel's tenor axis — the tenor pick moved into the
-- classification nav 2026-12-01) read this — a light distinct read,
-- never a code list (the conventions' run-scope rule: the page lists
-- what its data carries). tenor_code rides the select list so the
-- ORDER BY can sort by the RAW 'bond_tenor' CODE — ascending maturity
-- (a DISTINCT SELECT may only order by selected expressions, and the
-- decoded labels' alphabetical order would scramble the ladder; the
-- API mapper drops the helper column).
--
-- The (curve, tenor) axis comes from a RECURSIVE LOOSE-INDEX-SCAN
-- (skip-scan) CTE over the PK's (curve, tenor) prefix: each step seeks
-- the next strictly-greater (curve, tenor) tuple, so the registry costs
-- one index probe per series (~1 per output row) instead of an
-- index-only scan of all 2.59M line entries + hash-aggregate (plan cost
-- ~170k, 6.5s measured 2026-12-09 — PG has no native loose index scan;
-- rewrite measured plan cost 58.8, report_G2 #3). The decode fragment
-- decodes the CTE alias's raw tenor code — same 's.tenor' reference the
-- caller passes.
-- Serves GET /api/analysis/debt/roof-floor/registry
-- args:
--   tenor_decode: fragment — labelDecodeSql("bond_tenor", "s.tenor")
    WITH RECURSIVE series AS (
        (SELECT curve, tenor
           FROM analysis.debt_roof_floor_lines
          ORDER BY curve, tenor
          LIMIT 1)
        UNION ALL
        SELECT n.curve, n.tenor
          FROM series t
          CROSS JOIN LATERAL (
                SELECT d.curve, d.tenor
                  FROM analysis.debt_roof_floor_lines d
                 WHERE (d.curve, d.tenor) > (t.curve, t.tenor)
                 ORDER BY d.curve, d.tenor
                 LIMIT 1
               ) n
    )
    SELECT s.curve,
           k.name           AS curve_name,
           k.industry_label AS family,
           s.tenor          AS tenor_code,
           {{tenor_decode}} AS tenor
    FROM series s
    JOIN static.debt_classification k ON k.code = s.curve
    ORDER BY s.curve, s.tenor
