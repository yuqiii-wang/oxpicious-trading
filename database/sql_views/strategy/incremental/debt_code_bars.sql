-- Replayable bar date bounds (first_date, last_date) for sec_type='debt'
-- codes from analysis.debt_roof_floor_lines (period 60), capped at the
-- analysis horizon. Debt counterpart of strategy/incremental/code_bars.sql.
-- Executed by strategy/_common/incremental.py (IncrementalPlanner.plan).
-- args:
--   codes: value text[] — '<curve>_<tenor>' series keys
--   curves: value text[] — distinct curve keys for PK index pushdown
--   tenors: value smallint[] — distinct bond_tenor codes for PK index pushdown
--   horizon: value date or None — analysis horizon cap
    SELECT l.curve || '_' || tl.label AS code,
           MIN(l.date) AS first_date,
           MAX(l.date) AS last_date
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    WHERE l.period = 60
      AND l.curve = ANY({{curves}}::text[])
      AND l.tenor = ANY({{tenors}}::smallint[])
      AND (l.curve || '_' || tl.label) = ANY({{codes}}::text[])
      AND ({{horizon}}::date IS NULL OR l.date <= {{horizon}}::date)
    GROUP BY l.curve || '_' || tl.label
