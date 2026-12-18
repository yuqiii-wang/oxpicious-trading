-- The ORACLE's signal pickup — OHLC LEFT JOINed with the hindsight
-- pivot rows of analysis.oracle_signals (the strategy side's ONLY
-- oracle input; the pivot math + the favorable-move grading live in
-- analysis.oracle_signals and are never recomputed here).
-- Executed by strategy/factors_and_algos/_oracle/signals.py
-- (OracleSignalSource.fetch) for the non-debt scopes — the equity
-- scopes' bars come from their own basic_stats table (the debt scope
-- rides strategy/debt/oracle_signals.sql over the constant-duration
-- debt series).
-- analysis.oracle_signals is keyed (sec_type, code, date): one pivot
-- row per date by construction, so the LEFT JOIN keeps every bar and
-- never duplicates one. Non-pivot bars carry NULL oracle_* columns.
-- The code set partitions and seeks the primary key.
-- args:
--   sec_type: value text — the scope's sec_type name (index / etf / stock)
--   sec_code: value smallint — its static.label_dim 'sec_type' code
--   bars_table: fragment — the scope's stats.<sec_type>_basic_stats table
--   codes: value text[] — the run's PASSED scope (_common.code_scope.CodeScope), never a stored list
SELECT
    {{sec_type}}::text AS sec_type,
    b.code, b.date,
    b.open  AS open_price,
    b.high  AS high_price,
    b.low   AS low_price,
    b.close AS close_price,
    o.action       AS oracle_action,
    o.window_days  AS oracle_window_days,
    o.ext_price    AS oracle_ext_price,
    o.confidence   AS oracle_confidence
FROM {{bars_table}} b
LEFT JOIN analysis.oracle_signals o
  ON o.code = b.code AND o.date = b.date
 AND o.sec_type = {{sec_code}}::smallint
WHERE b.code = ANY({{codes}}::text[])
ORDER BY b.code, b.date ASC
