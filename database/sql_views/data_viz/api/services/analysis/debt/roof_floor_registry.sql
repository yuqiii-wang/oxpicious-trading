-- Debt analytics — the roof/floor REGISTRY (analysis.debt_roof_floor_
-- lines' series axis): every (curve, tenor) series the roof/floor stack
-- builds — the treasury curve at every published bond tenor + the 12
-- ChinaBond credit curves at every published tenor (derived from the
-- sources, never a pinned list), with
-- the curve's display name + family off its classification row. The
-- SHORT-TERM MOVEMENTS page's nav scope (which L3 curve chips are
-- enabled) + the nav's TENOR next-level row (the Short-Term Tech curve
-- signal panel's tenor axis — the tenor pick moved into the
-- classification nav 2026-12-01) read this — a light distinct read,
-- never a code list (the conventions' run-scope rule: the page lists
-- what its data carries). tenor_code rides the select list so the
-- ORDER BY can sort by the RAW 'bond_tenor' CODE — ascending maturity
-- (a DISTINCT SELECT may only order by selected expressions, and the
-- decoded labels' alphabetical order would scramble the ladder; the
-- API mapper drops the helper column).
-- Serves GET /api/analysis/debt/roof-floor/registry
-- args:
--   tenor_decode: fragment — labelDecodeSql("bond_tenor", "s.tenor")
    SELECT DISTINCT
           s.curve,
           k.name           AS curve_name,
           k.industry_label AS family,
           s.tenor          AS tenor_code,
           {{tenor_decode}} AS tenor
    FROM analysis.debt_roof_floor_lines s
    JOIN static.debt_classification k ON k.code = s.curve
    ORDER BY s.curve, s.tenor
