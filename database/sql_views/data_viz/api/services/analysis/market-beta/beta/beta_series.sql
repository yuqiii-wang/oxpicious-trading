-- Beta & Excess view — rolling OLS market beta + rolling correlation for
-- the selected industries vs ONE broad-market benchmark, computed at read
-- time from the same daily closes the page already shows (NO pipeline
-- table): industry composite = stats.industry_basic_stats mean_close of one
-- pool slice (the UI passes 'all'), benchmark = stats.index_basic_stats
-- close, paired on date (rows exist only when BOTH sides have a close that
-- day).
--
-- MATH (the canonical market-model regression r_i = α + β·r_m + ε):
--   β  = (n·Σxy − Σx·Σy) / (n·Σx² − (Σx)²)      over the trailing window
--   ρ  = (n·Σxy − Σx·Σy) / sqrt((n·Σx² − (Σx)²)·(n·Σy² − (Σy)²))
--   (β = ρ·σ_i/σ_m; α, R², capture ratios are derived client-side from the
--   same returned series.)
-- Windows are ROWS frames over the PAIRED rows (a date where either side
-- has no close contributes nothing); a window's beta/corr is emitted only
-- when at least half its rows carry a valid return pair (min_periods =
-- window/2), else NULL.
--
-- args:
--   benchmark_code: value text — the benchmark index code
--   industry_ids:   value text[] — the industry ids to compute
--   pool_size:      value smallint — the static.label_dim 'pool_size' code
--                   (3 = 'all')
WITH paired AS (
    SELECT
        ibs.industry_id,
        ibs.date,
        ibs.mean_close AS industry_close,
        b.close AS benchmark_close
    FROM stats.industry_basic_stats ibs
    JOIN stats.index_basic_stats b
        ON b.code = {{benchmark_code}}::text
       AND b.date = ibs.date
       AND b.close IS NOT NULL
    WHERE ibs.industry_id = ANY({{industry_ids}}::text[])
      AND ibs.pool_size = {{pool_size}}::smallint
      AND ibs.aggregation_src = 3
      AND ibs.mean_close IS NOT NULL
),
ret AS (
    SELECT
        r.*,
        -- x = the REGRESSOR (benchmark return), y = the dependent (industry
        -- return): β = cov(x,y)/var(x) = Cov(r_i,r_m)/Var(r_m). (The 2026-12-12
        -- A/B study caught the first draft assigning them the other way
        -- around — that computed the INVERSE beta, cov/var(r_i).)
        CASE WHEN r_i IS NOT NULL AND r_b IS NOT NULL THEN r_b END AS x,
        CASE WHEN r_i IS NOT NULL AND r_b IS NOT NULL THEN r_i END AS y
    FROM (
        SELECT
            industry_id,
            date,
            industry_close,
            benchmark_close,
            (industry_close - LAG(industry_close) OVER w)
                / NULLIF(LAG(industry_close) OVER w, 0) AS r_i,
            (benchmark_close - LAG(benchmark_close) OVER w)
                / NULLIF(LAG(benchmark_close) OVER w, 0) AS r_b
        FROM paired
        WINDOW w AS (PARTITION BY industry_id ORDER BY date)
    ) r
),
sums AS (
    SELECT
        industry_id, date, industry_close, benchmark_close,
        COUNT(x) OVER w60  AS n60,
        SUM(x) OVER w60    AS sx60,  SUM(y) OVER w60    AS sy60,
        SUM(x * y) OVER w60 AS sxy60,
        SUM(x * x) OVER w60 AS sxx60,
        SUM(y * y) OVER w60 AS syy60,
        COUNT(x) OVER w120 AS n120,
        SUM(x) OVER w120   AS sx120, SUM(y) OVER w120   AS sy120,
        SUM(x * y) OVER w120 AS sxy120,
        SUM(x * x) OVER w120 AS sxx120,
        SUM(y * y) OVER w120 AS syy120,
        COUNT(x) OVER w252 AS n252,
        SUM(x) OVER w252   AS sx252, SUM(y) OVER w252   AS sy252,
        SUM(x * y) OVER w252 AS sxy252,
        SUM(x * x) OVER w252 AS sxx252,
        SUM(y * y) OVER w252 AS syy252
    FROM ret
    WINDOW
        w60  AS (PARTITION BY industry_id ORDER BY date
                 ROWS BETWEEN 59 PRECEDING AND CURRENT ROW),
        w120 AS (PARTITION BY industry_id ORDER BY date
                 ROWS BETWEEN 119 PRECEDING AND CURRENT ROW),
        w252 AS (PARTITION BY industry_id ORDER BY date
                 ROWS BETWEEN 251 PRECEDING AND CURRENT ROW)
)
SELECT
    industry_id,
    date,
    industry_close,
    benchmark_close,
    -- β_W = (n·Σxy − Σx·Σy) / (n·Σx² − (Σx)²), emitted when ≥ half the
    -- window's rows carry a valid return pair.
    CASE WHEN n60 >= 30 THEN
        (n60 * sxy60 - sx60 * sy60)
        / NULLIF(n60 * sxx60 - sx60 * sx60, 0)
    END AS beta_60,
    CASE WHEN n120 >= 60 THEN
        (n120 * sxy120 - sx120 * sy120)
        / NULLIF(n120 * sxx120 - sx120 * sx120, 0)
    END AS beta_120,
    CASE WHEN n252 >= 126 THEN
        (n252 * sxy252 - sx252 * sy252)
        / NULLIF(n252 * sxx252 - sx252 * sx252, 0)
    END AS beta_252,
    -- ρ_W = cov / sqrt(var_x · var_y) over the same windows.
    CASE WHEN n60 >= 30 THEN
        (n60 * sxy60 - sx60 * sy60)
        / NULLIF(sqrt(NULLIF(n60 * sxx60 - sx60 * sx60, 0)
                      * NULLIF(n60 * syy60 - sy60 * sy60, 0)), 0)
    END AS corr_60,
    CASE WHEN n120 >= 60 THEN
        (n120 * sxy120 - sx120 * sy120)
        / NULLIF(sqrt(NULLIF(n120 * sxx120 - sx120 * sx120, 0)
                      * NULLIF(n120 * syy120 - sy120 * sy120, 0)), 0)
    END AS corr_120,
    CASE WHEN n252 >= 126 THEN
        (n252 * sxy252 - sx252 * sy252)
        / NULLIF(sqrt(NULLIF(n252 * sxx252 - sx252 * sx252, 0)
                      * NULLIF(n252 * syy252 - sy252 * sy252, 0)), 0)
    END AS corr_252
FROM sums
ORDER BY industry_id, date ASC
