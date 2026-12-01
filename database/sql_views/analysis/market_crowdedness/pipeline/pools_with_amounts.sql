-- Market crowdedness — which of the given member stock codes have EVER
-- traded: at least one stats.stock_liquidity_margin row with
-- trading_amount > 0 over the FULL history (not the run's window).
-- args:
--   stock_codes: value text[] — the sorted member stock codes to probe
--
-- The frozen-roster coverage check's verification step: a pool none of
-- whose members ever traded cannot derive a year hot set from ANY load
-- window, so it must not widen the window to a FULL backfill (which
-- would re-fetch and recompute the whole history every incremental run
-- for a roster that can never exist).
    SELECT DISTINCT code AS stock_code
    FROM stats.stock_liquidity_margin
    WHERE code = ANY({{stock_codes}}::text[])
      AND trading_amount > 0
