-- The strategy singleton's --archive run-coverage compare — the TARGET
-- side: the (code, trade_date) keys of strategy.strategy_daily for the
-- run's own algo scope (its LIVE baseline runs: one run per
-- strategy / sec_type / code / config — strategy_identity's natural
-- key), plus each run's identity period so the compare can bound the
-- per-code stored span (a run with NO daily rows reads its whole
-- identity period as the span — the degenerate-loss case). LEFT JOIN so
-- a live run whose daily rows were lost still appears. Keys only
-- (key-grain compare — never a value compare of derived rows).
-- The engine's generic target fetch (_common.archive_compare) cannot
-- express the identity join / the trade_date rename, so the compare
-- runs at the (date, code) grain here and intersects with the run's own
-- algo scope before deciding verdicts (user-directed 2026-12-16).
-- Serves strategy/_common/archive.py (RunSourceCoverageCompare).
-- args:
--   strategy_name: value text — the run identity (algo name / portfolio:...)
--   sec_type: value text — 'index' | 'etf' | 'stock' | 'debt'
--   codes: value text[] — the run's resolved scope
    SELECT i.code, i.start_date, i.end_date, d.trade_date
      FROM strategy.strategy_identity i
      LEFT JOIN strategy.strategy_daily d ON d.seq_id = i.seq_id
     WHERE i.strategy_name = {{strategy_name}}::text
       AND i.sec_type = {{sec_type}}::text
       AND i.code = ANY({{codes}}::text[])
       AND i.is_active
       AND i.parent_seq_id IS NULL
