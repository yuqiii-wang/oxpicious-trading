-- Valuation pipeline (analysis/valuation) — the CREDIT curves' spread to
-- the same-tenor treasury (stats.debt_credit_curve.spread_pct, built by
-- builds.bond: credit yield minus the same-tenor CGB yield, percentage
-- points; NULL where no same-tenor CGB tenor publishes; the composite
-- mean tenors are bucket means). Read from the SOURCE column — the
-- spread-to-treasury valuation metric must match builds.bond exactly
-- (a mean tenor's treasury leg is a bucket mean, not a single column).
-- Long grain, every published (curve, tenor) pair.
-- args: none
    SELECT extract(epoch from c.date)::float8 AS date_epoch,
           k.code                             AS curve,
           c.tenor,
           c.spread_pct::float8               AS spread_pct
    FROM stats.debt_credit_curve c
    JOIN static.debt_classification k ON k.credit_curve = c.credit_curve
    ORDER BY c.date, k.code, c.tenor
