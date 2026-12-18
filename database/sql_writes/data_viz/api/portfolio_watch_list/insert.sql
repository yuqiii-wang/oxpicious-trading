-- SQL write action — strategy.watch_list INSERT (tick a code onto the
-- Portfolio page's watch list).
-- Executed by data_viz/api/services/strategy/portfolio.ts
--   (addPortfolioWatchItem — POST /api/strategy/portfolio/watch-list)
--
-- Params (node-postgres $n, in order):
--   $1 sec_type  TEXT — index | etf | stock | debt
--   $2 code      TEXT — the security code
-- Re-ticking an existing row refreshes added_at (the list's newest-first
-- tiebreak stays honest).
INSERT INTO strategy.watch_list (sec_type, code)
VALUES ($1::text, $2::text)
ON CONFLICT (sec_type, code)
DO UPDATE SET added_at = now();
