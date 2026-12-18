-- The compounding audit's CELL population: each standalone trading
-- family's PLAIN bearer cells (signal_rules is_compounding FALSE,
-- is_valid TRUE — the cells a twin may bear) and their CO-FIRE TWINS
-- (is_compounding TRUE — the twin row carries its OWN is_valid
-- verdict), each LEFT JOINed to its LATEST dated snapshot from
-- history_signal_performance (the same key with is_compounding
-- matched, max(date) per cell). is_twin splits the arms. as_of_epoch
-- is the twin's compounding evidence as-of (rule_params.compounding
-- .as_of) as epoch float8 (plain cells ride NULL).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
WITH latest_plain AS (
    SELECT DISTINCT ON (p.code, p.sec_type, p.signal_type,
                        p.signal_sub_type, p.trend, p.regime_state, p.action)
           p.code, p.sec_type, p.signal_type, p.signal_sub_type,
           p.trend, p.regime_state, p.action,
           p.dir_ave_pct, p.hit_rate
    FROM analysis_signals.history_signal_performance p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.is_in_portfolio = FALSE
      AND NOT p.is_compounding
    ORDER BY p.code, p.sec_type, p.signal_type, p.signal_sub_type,
             p.trend, p.regime_state, p.action, p.date DESC
),
latest_twin AS (
    SELECT DISTINCT ON (t.code, t.sec_type, t.signal_type,
                        t.signal_sub_type, t.trend, t.regime_state, t.action)
           t.code, t.sec_type, t.signal_type, t.signal_sub_type,
           t.trend, t.regime_state, t.action,
           t.dir_ave_pct, t.hit_rate
    FROM analysis_signals.history_signal_performance t
    WHERE t.sec_type = {{sec_type}}::smallint
      AND t.is_compounding
    ORDER BY t.code, t.sec_type, t.signal_type, t.signal_sub_type,
             t.trend, t.regime_state, t.action, t.date DESC
)
SELECT FALSE AS is_twin,
       r.code, r.sec_type, r.signal_type, r.signal_sub_type,
       r.trend, r.regime_state, r.action,
       r.is_valid,
       s.dir_ave_pct::float8,
       s.hit_rate::float8,
       NULL::float8 AS as_of_epoch
FROM analysis_signals.signal_rules r
LEFT JOIN latest_plain s
       ON s.code = r.code AND s.sec_type = r.sec_type
      AND s.signal_type = r.signal_type
      AND s.signal_sub_type = r.signal_sub_type
      AND s.trend = r.trend AND s.regime_state = r.regime_state
      AND s.action = r.action
WHERE r.sec_type = {{sec_type}}::smallint
  AND r.is_in_portfolio = FALSE
  AND NOT r.is_compounding
  AND r.is_valid
  AND r.action IN (0, 1)
UNION ALL
SELECT TRUE AS is_twin,
       r.code, r.sec_type, r.signal_type, r.signal_sub_type,
       r.trend, r.regime_state, r.action,
       r.is_valid,
       s.dir_ave_pct::float8,
       s.hit_rate::float8,
       EXTRACT(EPOCH FROM (r.rule_params->'compounding'->>'as_of')::date)::float8 AS as_of_epoch
FROM analysis_signals.signal_rules r
LEFT JOIN latest_twin s
       ON s.code = r.code AND s.sec_type = r.sec_type
      AND s.signal_type = r.signal_type
      AND s.signal_sub_type = r.signal_sub_type
      AND s.trend = r.trend AND s.regime_state = r.regime_state
      AND s.action = r.action
WHERE r.sec_type = {{sec_type}}::smallint
  AND r.is_in_portfolio = FALSE
  AND r.is_compounding
  AND r.action IN (0, 1)
