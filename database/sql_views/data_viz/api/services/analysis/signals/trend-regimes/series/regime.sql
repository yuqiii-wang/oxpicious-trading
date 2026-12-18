-- Trends & Regimes day series — the REGIME rule's underlying: one
-- security's per-date market-regime states off stats.market_regimes (the
-- registry builds.market_regimes fills — IMPORTED verbatim, never
-- recomputed) with the two evidence columns the regime was classified
-- from (vol_z / amt_z — NULL on the registry's no-state days, which carry
-- the calm label). The regime SMALLINT code decodes through
-- static.label_dim 'regime' at this boundary.
-- Serves GET /api/analysis/signals/trend-regimes/series (the regime sub type)
-- args:
--   sec_type:      value smallint — static.label_dim 'sec_type' code
--   codes:         value text[] — the security's STORED code forms (a
--                  stock's bare pick = its suffix variants; etf / index /
--                  industry keys are one form)
--   regime_decode: fragment — labelDecodeSql("regime", "g.regime")
    SELECT g.date,
           g.regime,
           {{regime_decode}} AS regime_label,
           g.vol_z,
           g.amt_z
    FROM stats.market_regimes g
    WHERE g.sec_type = {{sec_type}}::smallint
      AND g.code = ANY({{codes}}::text[])
    ORDER BY g.date
