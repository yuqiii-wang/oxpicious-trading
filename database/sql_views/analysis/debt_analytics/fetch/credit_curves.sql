-- Debt analytics pipeline (analysis/debt_analytics) — the ChinaBond
-- CREDIT curve yields (中短期票据 / 城投债 / 二级资本债 / 同业存单, by
-- rating), long grain. Feeds the yield-streaks table (debt_yield_
-- streaks, pinned tenors) AND the roof/floor registry (every published
-- tenor since 2026-12-01 — the UI's tenor filter reads the registry,
-- never a pinned list). The classification join carries the curve's
-- identity key ('mtn_aaa' …) — the streak table's `curve` column, the
-- same key the treasury curve rides as 'cgb'.
-- args:
--   tenor_filter: fragment — the pinned call's "AND c.tenor = ANY(...)
--           ::smallint[]" (the streak config's standard tenors); the
--           roof/floor call passes an empty fragment (every published
--           (curve, tenor) pair)
    SELECT extract(epoch from c.date)::float8 AS date_epoch,
           k.code                             AS curve,
           c.tenor,
           c.yield_pct::float8                AS yield_pct
    FROM stats.debt_credit_curve c
    JOIN static.debt_classification k ON k.credit_curve = c.credit_curve
    WHERE TRUE
      {{tenor_filter}}
    ORDER BY c.date, k.code, c.tenor
