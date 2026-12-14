-- Standard ChinaBond curve × tenor registry for Strategy Singleton &
-- Forecast (matches _common.code_scope.DEBT_* standard tenor vocabulary).
-- Serves GET /api/strategy/debt-tenors.
    SELECT DISTINCT l.curve, tl.label AS tenor, tl.sort_order
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    WHERE l.period = 60
      AND (
          (l.curve = 'cgb' AND tl.label IN ('1y', '5y', '10y', '30y', 'all', 'short', 'long'))
          OR (l.curve <> 'cgb' AND tl.label IN ('1y', '3y', '5y', '10y', 'all', 'short', 'long'))
      )
    ORDER BY l.curve ASC, tl.sort_order ASC
