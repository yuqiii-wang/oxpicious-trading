-- Analysis horizon for sec_type='debt' (ChinaBond yield curves):
-- MAX(date) in analysis.debt_roof_floor_lines (period 60), matching the
-- UI chart's series spine so strategy runs never extend past rendered rows.
-- Executed by strategy/_common/runner.py and strategy/forecast_next_day/fetch.py.
    SELECT MAX(date)
    FROM analysis.debt_roof_floor_lines
    WHERE period = 60
