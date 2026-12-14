-- Selectable debt Roof/Floor Trendlines signal families for
-- GET /api/strategy/singleton/signal-families?sec_type=debt: reads the three
-- debt_rf_* sub-types from static.label_dim paired with the standard debt
-- series footprint from analysis.debt_roof_floor_lines.
    WITH stats AS (
        SELECT COUNT(DISTINCT l.curve || '_' || tl.label)::int AS n_codes,
               COUNT(*)::int AS n_events,
               MAX(l.date) AS latest_date
        FROM analysis.debt_roof_floor_lines l
        JOIN static.label_dim tl
          ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
        WHERE l.period = 60
          AND (
              (l.curve = 'cgb' AND tl.label IN ('1y', '5y', '10y', '30y', 'all', 'short', 'long'))
              OR (l.curve <> 'cgb' AND tl.label IN ('1y', '3y', '5y', '10y', 'all', 'short', 'long'))
          )
    )
    SELECT ld.label AS name,
           s.n_events,
           s.n_codes,
           s.latest_date
    FROM static.label_dim ld
    CROSS JOIN stats s
    WHERE ld.domain = 'signal_sub_type'
      AND ld.code BETWEEN 6300 AND 6302
    ORDER BY ld.sort_order ASC
