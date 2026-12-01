-- SQL write action — stats.market_regime_spans DELETE (exact span rows by
-- primary key). Executed by builds/market_regimes/incremental.py
-- (MarketRegimesIncremental) for the ABSORBED previous spans: when a code's
-- first new row starts a run in the regime of its last stored span, that
-- span is not re-derived from an anchor inside it but EXTENDED — the fresh
-- span is written with the old span's start_date and trading-day count,
-- and the old row (same primary key) is removed here, inside the same
-- transaction. Reached when the audit anchor lies beyond the last stored
-- row (a code catching up on many new rows); the tail delete
-- (delete_from_anchor.sql) leaves this span alone because it ends before
-- the anchor.
--
-- Params (asyncpg $n, in order):
--   $1 sec_type     SMALLINT — the scoped static.label_dim sec_type code
--   $2 codes        TEXT[] — the codes whose previous span is absorbed
--   $3 regimes      SMALLINT[] — the absorbed spans' regime label codes
--   $4 start_dates  DATE[] — the absorbed spans' start dates
DELETE FROM stats.market_regime_spans AS s
USING unnest($2::text[], $3::smallint[], $4::date[]) AS a(code, regime, start_date)
WHERE s.sec_type = $1::smallint
  AND s.code = a.code
  AND s.regime = a.regime
  AND s.start_date = a.start_date
