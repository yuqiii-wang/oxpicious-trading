-- SQL write action — strategy.watch_list DELETE (un-tick a code from the
-- Portfolio page's watch list).
-- Executed by data_viz/api/services/strategy/portfolio.ts
--   (removePortfolioWatchItem — DELETE /api/strategy/portfolio/watch-list)
--
-- Params (node-postgres $n, in order):
--   $1 sec_type  TEXT — index | etf | stock | debt
--   $2 code      TEXT — the security code
DELETE FROM strategy.watch_list
WHERE sec_type = $1::text AND code = $2::text;
