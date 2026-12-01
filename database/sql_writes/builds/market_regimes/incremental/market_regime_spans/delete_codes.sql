-- SQL write action — stats.market_regime_spans DELETE (whole codes). The
-- spans twin of market_regimes/delete_codes.sql — executed by
-- builds/market_regimes/incremental.py (MarketRegimesIncremental) for the
-- DRIFTED and STALE code chunks, inside the same transaction as the
-- registry delete and the COPY that re-materializes the rebuilt codes'
-- spans (a rebuilt code's run boundaries move with its states).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type   SMALLINT — the scoped static.label_dim sec_type code
--   $2 codes      TEXT[] — the codes whose spans are deleted
DELETE FROM stats.market_regime_spans
WHERE sec_type = $1::smallint
  AND code = ANY($2::text[])
