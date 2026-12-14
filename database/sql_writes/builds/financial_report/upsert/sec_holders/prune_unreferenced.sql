-- SQL write action — stats.sec_holders DELETE (prune the unreferenced).
-- Executed by builds/financial_report/__main__.py through
-- HolderUpsert.prune_unreferenced_holders right after the run's position
-- rows are written: the registry is DERIVED from stats.sec_holder_positions
-- (a holder exists because some report's holder list names it), so a
-- registry row with no position row is a stale key — left behind when the
-- name normalization changed (a re-keyed holder lands on a new holder_id)
-- or when a --force purge reloaded its reports without it. Set-based: one
-- statement, every unreferenced row; the count comes back in the
-- completion tag. No params.
DELETE FROM stats.sec_holders h
 WHERE NOT EXISTS (
     SELECT 1
       FROM stats.sec_holder_positions p
      WHERE p.holder_id = h.holder_id)
