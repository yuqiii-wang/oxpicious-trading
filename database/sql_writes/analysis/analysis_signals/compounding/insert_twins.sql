-- SQL write action — the COMPOUNDING pass's TWIN rows (2026-12-15). One
-- co-fire twin beside each PLAIN trading cell the pass measured with
-- enough co-fire evidence: the SAME key, rule_entry and rule_params as
-- the plain row (joined on the cell key at write time — the copy can
-- never drift from the plain row), is_compounding TRUE, the twin's OWN
-- gate verdict in is_valid and its definition + evidence in
-- rule_params.compounding (plus the top-level is_compounding stamp — the
-- boosted-variant convention). signal_rule_id rides the column default
-- (a fresh id per row emission). The plain rows are never touched.
-- Executed by analysis/analysis_signals/compounding/runner.py
-- (CompoundingPass._write_twins), per code chunk after the scope's twin
-- WIPE (chunked_purge_async).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type  SMALLINT — the scope's sec_type code
--   $2 twins     TEXT     — the chunk's twin specs, JSON (cast ::jsonb):
--                          {code, signal_type, signal_sub_type, trend,
--                           regime_state, action, is_valid, compounding}
--   $3 codes     TEXT[]   — the statement's code chunk (the join stays on
--                          the chunk's hash partitions)
INSERT INTO analysis_signals.signal_rules
    (code, sec_type, signal_type, signal_sub_type, trend, regime_state,
     action, is_valid, is_in_portfolio, is_compounding, rule_entry,
     rule_params)
SELECT r.code, r.sec_type, r.signal_type, r.signal_sub_type, r.trend,
       r.regime_state, r.action,
       t.is_valid, FALSE, TRUE, r.rule_entry,
       r.rule_params
           || jsonb_build_object('is_compounding', TRUE,
                                 'compounding', t.compounding)
FROM jsonb_to_recordset($2::jsonb) AS t(
         code             text,
         signal_type      smallint,
         signal_sub_type  smallint,
         trend            smallint,
         regime_state     smallint,
         action           smallint,
         is_valid         boolean,
         compounding      jsonb)
JOIN analysis_signals.signal_rules r
  ON r.code = t.code
 AND r.sec_type = $1
 AND r.signal_type = t.signal_type
 AND r.signal_sub_type = t.signal_sub_type
 AND r.trend = t.trend
 AND r.regime_state = t.regime_state
 AND r.action = t.action
 AND r.code = ANY($3::text[])
WHERE r.is_valid
  AND NOT r.is_in_portfolio
  AND NOT r.is_compounding
