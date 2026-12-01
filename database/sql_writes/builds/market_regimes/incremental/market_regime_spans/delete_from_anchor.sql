-- SQL write action — stats.market_regime_spans DELETE (each code's span
-- TAIL). Executed by builds/market_regimes/incremental.py
-- (MarketRegimesIncremental) for the codes that only GAIN rows: every
-- stored span ending on or after the code's spans anchor is dropped and
-- re-derived from the fresh states (the anchor is the later of the audit
-- anchor and the last stored span's start — only the tail a new row can
-- change is touched; earlier spans stay as stored). Inside the code
-- chunk's ONE transaction with the COPY of the re-derived spans, so the
-- shading table never shows a hole. A span that ENDS before the anchor but
-- is absorbed into the re-derived first run is removed separately
-- (delete_by_key.sql).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type   SMALLINT — the scoped static.label_dim sec_type code
--   $2 codes      TEXT[] — the codes whose span tails are deleted
--   $3 anchors    DATE[] — per-code spans anchor, parallel to codes
DELETE FROM stats.market_regime_spans AS s
USING unnest($2::text[], $3::date[]) AS a(code, anchor)
WHERE s.sec_type = $1::smallint
  AND s.code = a.code
  AND s.end_date >= a.anchor
