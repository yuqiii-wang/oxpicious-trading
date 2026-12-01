-- SQL write action — stats.market_regimes DELETE (whole codes). Executed
-- by builds/market_regimes/incremental.py (MarketRegimesIncremental) for
-- exactly the codes whose rows are rebuilt from scratch or purged:
--   - DRIFTED codes — the drift audit found the stored rows no longer
--     reproduce from the source, so the code's whole history is
--     recomputed and this clears its previous rows first;
--   - STALE codes — stored, but no longer in the active universe (delisted
--     / long suspended), whose rows the wholesale build used to drop with
--     the scope purge.
-- Inside the code chunk's ONE transaction together with the COPY that
-- follows, so a code is never left half-populated. Brand-new codes are in
-- the list too (nothing to delete — the same code path as a rebuild).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type   SMALLINT — the scoped static.label_dim sec_type code
--   $2 codes      TEXT[] — the codes whose rows are deleted
DELETE FROM stats.market_regimes
WHERE sec_type = $1::smallint
  AND code = ANY($2::text[])
