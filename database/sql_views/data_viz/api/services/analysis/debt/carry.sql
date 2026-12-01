-- Debt analytics — the CGB tenor carry & roll-down panel per trading
-- day: the DR007 fixing funding rate, each tenor's carry, one-year
-- roll-down and their sum (percentage points per year). The UI slices
-- via dataZoom — the whole history is served.
-- Serves GET /api/analysis/debt/carry
-- args: none
    SELECT c.date,
           c.funding_rate,
           c.carry_1y,
           c.carry_2y,
           c.carry_3y,
           c.carry_5y,
           c.carry_7y,
           c.carry_10y,
           c.carry_15y,
           c.carry_20y,
           c.carry_30y,
           c.rolldown_2y,
           c.rolldown_3y,
           c.rolldown_5y,
           c.rolldown_7y,
           c.rolldown_10y,
           c.rolldown_15y,
           c.rolldown_20y,
           c.rolldown_30y,
           c.excess_return_1y,
           c.excess_return_2y,
           c.excess_return_3y,
           c.excess_return_5y,
           c.excess_return_7y,
           c.excess_return_10y,
           c.excess_return_15y,
           c.excess_return_20y,
           c.excess_return_30y
    FROM analysis.debt_carry c
    ORDER BY c.date ASC
