-- Yield series per debt curve x tenor code ('cgb_10y' shape) from
-- analysis.debt_roof_floor_lines (period 60, one row per published session).
-- Index-pushdown filters on curve and tenor hit pk_debt_roof_floor_lines;
-- exact pair membership filters on (curve || '_' || tl.label).
-- Executed by strategy/_common/debt_series.py (fetch_debt_ohlc_df).
-- args:
--   codes: value text[] — '<curve>_<tenor>' series keys
--   curves: value text[] — distinct curve keys for PK index pushdown
--   tenors: value smallint[] — distinct bond_tenor codes for PK index pushdown
    SELECT l.curve || '_' || tl.label AS code,
           l.curve,
           tl.label AS tenor,
           l.date,
           l.yield_pct::float8 AS yield_pct
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    WHERE l.period = 60
      AND l.curve = ANY({{curves}}::text[])
      AND l.tenor = ANY({{tenors}}::smallint[])
      AND (l.curve || '_' || tl.label) = ANY({{codes}}::text[])
    ORDER BY code ASC, l.date ASC
