-- The holder registry with each holder's OBSERVED 股东性质 values across
-- its position rows. The registry grain carries no nature of its own, and
-- the holder-type rule (database/sec_statics/holder_type_rules.json) takes
-- a holder's WHOLE nature set — the state-owned flag (国有法人) may sit on
-- one position row while the others print none. Used by
-- builds/financial_report/reclassify.py (HolderReclassifier) through
-- HolderUpsert.load_holder_records: every holder for a --reclassify run, or
-- only the holders an incremental run touched.
-- args:
--   scope_pred: fragment — empty for every holder, or the WHERE clause
--                narrowing the read to the touched holders
SELECT h.holder_id,
       h.name,
       h.type,
       h.sub_type,
       h.aliases,
       array_remove(array_agg(DISTINCT p.holder_nature), NULL) AS natures
  FROM stats.sec_holders h
  LEFT JOIN stats.sec_holder_positions p
    ON p.holder_id = h.holder_id
{{scope_pred}}
 GROUP BY h.holder_id, h.name, h.type, h.sub_type, h.aliases
 ORDER BY h.holder_id
