-- Debt Roof/Floor Trendlines signal inputs per '<curve>_<tenor>' code:
-- yield_pct + 60d OLS channel (method=3, period=60) + 120d anchor trendline
-- (method=0, period=120) roof/floor estimates per published session.
-- Index-pushdown filters on curve and tenor hit pk_debt_roof_floor_lines.
-- Executed by strategy/factors_and_algos/_debt/algo.py.
-- args:
--   codes: value text[] — '<curve>_<tenor>' series keys
--   curves: value text[] — distinct curve keys for PK index pushdown
--   tenors: value smallint[] — distinct bond_tenor codes for PK index pushdown
--   channel_method: value smallint — ROOF_FLOOR_METHOD_CODE['channel'] (3)
--   trendline_method: value smallint — ROOF_FLOOR_METHOD_CODE['trendline'] (0)
    SELECT l.curve || '_' || tl.label AS code,
           l.curve,
           tl.label AS tenor,
           l.date,
           l.yield_pct::float8 AS yield_pct,
           ch60.roof_estimate::float8 AS ch60_roof,
           ch60.floor_estimate::float8 AS ch60_floor,
           tl120.roof_estimate::float8 AS tl120_roof,
           tl120.floor_estimate::float8 AS tl120_floor
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    LEFT JOIN analysis.debt_roof_floor_estimates ch60
      ON ch60.curve = l.curve
     AND ch60.tenor = l.tenor
     AND ch60.date = l.date
     AND ch60.period = 60
     AND ch60.method = {{channel_method}}::smallint
    LEFT JOIN analysis.debt_roof_floor_estimates tl120
      ON tl120.curve = l.curve
     AND tl120.tenor = l.tenor
     AND tl120.date = l.date
     AND tl120.period = 120
     AND tl120.method = {{trendline_method}}::smallint
    WHERE l.period = 60
      AND l.curve = ANY({{curves}}::text[])
      AND l.tenor = ANY({{tenors}}::smallint[])
      AND (l.curve || '_' || tl.label) = ANY({{codes}}::text[])
    ORDER BY code ASC, l.date ASC
