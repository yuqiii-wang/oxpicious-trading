-- Yield series + display name for one ChinaBond curve×tenor key on the
-- Strategy Singleton backtest endpoint (sec_type='debt').
-- Serves runSingletonBacktest when sec_type='debt'.
-- args:
--   curve: value text — static.debt_classification.code ('cgb', 'mtn_aaa', ...)
--   tenor_code: value smallint — static.label_dim 'bond_tenor' code
    SELECT l.date,
           l.yield_pct::float8 AS yield_pct,
           c.name AS curve_name
    FROM analysis.debt_roof_floor_lines l
    LEFT JOIN static.debt_classification c
      ON c.code = l.curve
    WHERE l.period = 60
      AND l.curve = {{curve}}::text
      AND l.tenor = {{tenor_code}}::smallint
    ORDER BY l.date ASC
