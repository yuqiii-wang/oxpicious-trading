-- The run's codes' trailing FIXED-ANCHOR momentum axes (analysis.
-- mov_ave_momentum, the momentum family's value source) as log-return
-- columns — ln(1.0 + momentum_{axis}), the family fetch's own boundary
-- transform — oldest-first. The forecast's momentum BAR input: the
-- per-code adaptive trailing-window quantile tails + the axis's own
-- trailing σ (the depth normalizer) computed over the REAL history
-- (the engine's bars are SHIFTED one row). Only the FIXED anchors
-- (5days / 20days) are close-derivable for a synthetic day; the
-- vol-adaptive axes (short/mid/long) are upstream-chosen lookbacks and
-- stay out of the forecast scope.
-- ROW ADMISSION = the momentum family's own (momentum_inputs): the
-- momentum row joins its base bar and keeps only the bars the family
-- fetch admits — close NOT NULL and NOT OHLC-estimated. An estimated
-- bar can carry a degenerate close (0.0 on 2026-10-19 for 000867 /
-- 000869, i.e. momentum -1.0), and ln(1 + (-1)) is ln(0) — a PostgreSQL
-- error over the full index universe (2026-11-30); the family never
-- sees such a row, so neither does the forecast.
-- args:
--   momentum_table: fragment — analysis.mov_ave_momentum
--   price_base: fragment — the PRICE_SOURCE base table/alias per sec_type
--     (yields the alias b — the same fragment the closes view takes)
--   ohl_est_filter: fragment — the OHL_EST_FILTER exclusion per sec_type
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
--   row_limit: value int — the per-code trailing row cap (bar window + 1)
--   logret_raw_cols: fragment — the ln(1+momentum_{axis}) ::float8 select list
--   logret_cols: fragment — the outer plain column names
SELECT code, date, {{logret_cols}} FROM (
    SELECT m.code AS code, m.date AS date,{{logret_raw_cols}},
           ROW_NUMBER() OVER (PARTITION BY m.code ORDER BY m.date DESC) AS rn
    FROM {{momentum_table}} m
    JOIN (SELECT b.code AS code, b.date AS date
            FROM {{price_base}}
           WHERE b.close IS NOT NULL{{ohl_est_filter}}) b
      ON b.code = m.code AND b.date = m.date
    WHERE m.sec_type = {{sec_type}} AND m.code = ANY({{codes}})
) ranked
WHERE rn <= {{row_limit}}
ORDER BY code, date
