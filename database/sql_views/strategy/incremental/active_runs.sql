-- Strategy incremental planner — each code's ACTIVE baseline run for one
-- strategy_name: the live run the runner extends in place (one run per
-- strategy / sec_type / code / config). Baseline = parent_seq_id IS NULL
-- (scenario children never take part); DISTINCT ON keeps the newest active
-- run should more than one ever exist.
-- Serves strategy/_common/incremental.py (IncrementalPlanner.plan).
-- args:
--   strategy_name: value text — the run identity (algo name / portfolio:...)
--   sec_type: value text — 'index' | 'etf' | 'stock'
--   codes: value text[] — the run's codes
SELECT DISTINCT ON (code)
       seq_id, code, start_date, end_date, seq_no,
       params::text AS params
FROM strategy.strategy_identity
WHERE strategy_name = {{strategy_name}}::text
  AND sec_type = {{sec_type}}::text
  AND code = ANY({{codes}}::text[])
  AND is_active
  AND parent_seq_id IS NULL
ORDER BY code, end_date DESC, seq_id DESC
