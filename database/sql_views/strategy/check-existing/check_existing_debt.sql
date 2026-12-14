-- Check if a strategy run already exists for a sec_type='debt' curve×tenor
-- code and report staleness vs analysis.debt_roof_floor_lines (period 60).
-- Debt counterpart of strategy/check-existing/check_existing.sql.
-- Serves GET /api/strategy/singleton/check when sec_type='debt'.
-- args:
--   strategy_name: value text — algo name or portfolio name
--   code: value text — '<curve>_<tenor>' series key
--   curve: value text — static.debt_classification.code
--   tenor_code: value smallint — bond_tenor label code
    SELECT si.seq_id, si.seq_no, si.start_date, si.end_date, si.scenario,
           si.status, si.fault_tolerance,
           m.analysis_latest_date,
           COALESCE(si.end_date IS NULL
                      OR si.end_date < m.analysis_latest_date, false) AS stale
    FROM strategy.strategy_identity si
    CROSS JOIN (
        SELECT MAX(l.date) AS analysis_latest_date
        FROM analysis.debt_roof_floor_lines l
        WHERE l.period = 60
          AND l.curve = {{curve}}::text
          AND l.tenor = {{tenor_code}}::smallint
    ) m
    WHERE si.strategy_name = {{strategy_name}}::text
      AND si.sec_type = 'debt'
      AND si.code = {{code}}::text
    ORDER BY si.is_active DESC, si.seq_no DESC
    LIMIT 1
