-- ============================================================================
--  Holiday / weekend study — WHAT EACH SESSION LOOKED LIKE. One row per
--  (sec_type, scope, trading session): the cross-section of the run
--  scope on that session — how its codes returned and how much they
--  traded — which the API's sql views aggregate by the session's holiday
--  position (analysis.holiday_days) into the weekend / short-holiday /
--  long-holiday profiles.
--
--    Table: analysis.holiday_study_days
--    PK: (sec_type, scope, date) — unpartitioned (~243 rows/year per scope)
--
--  RUN SCOPE (scope — static.label_dim 'code_scope') is a PASSED
--  argument, never a constant (_common.code_scope.CodeScope): a row
--  records WHICH codes of the sec_type its cross-section aggregates
--  over — all (the sec_type's universe), important (the curated
--  importance_rank <= 1 codes), test, or explicit codes.
--
--  STUDIED HYPOTHESIS (user-directed 2026-12-13): facing a coming
--  weekend or holiday some investors sell to step away from the holiday
--  risk and individuals cash out positions to spend — so the sessions
--  before a closure are weak / thin and the sessions after it recover.
--  The evidence study (temp_scripts/holiday_evidence_study_2026-12-13)
--  found the TURNOVER half solid (the market thins out ahead of a
--  holiday and floods back after), the return half weaker and
--  outlier-driven — which is why every column here is a cross-section
--  summary and the API reports medians / win rates / counts, not means
--  of single events.
--
--  POPULATION
--    analysis.holiday_study (weekly). Incremental by missing sessions
--  (the calendar sessions the scope's source covers but the table does
--  not) plus a refresh of the newest sessions — bar arrival is
--  staggered, so a session written on its own night can carry an
--  incomplete cross-section. --force deletes the run's (sec_type, scope)
--  rows and regenerates. Sources: the sec_type's bars table (return
--  cross-section) + its trading-amount table (scope turnover) through
--  database/sql_views/analysis/holiday_study/.
--
--  METRIC DEFINITIONS (all over the scope's codes with a valid return)
--    n_codes           count of those codes
--    up_ratio          share with a positive return
--    down_ratio        share with a negative one
--    median_ret        percentile_cont(0.5) of the returns, PERCENT
--    mean_ret          plain mean, PERCENT
--    trimmed_mean_ret  mean of the returns with |ret| < 20 percent — a
--                      new listing's first-day jump stays out
--    turnover          the scope's total trading amount, yuan
--    amt_vs_ma20       turnover / mean turnover of the PRIOR 20 calendar
--                      sessions − 1: the 缩量 / 放量 gauge (negative =
--                      thinner than its own 20-session mean)
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: How a security universe behaved on each trading session — the median and mean return of its codes, the share that rose or fell, and how its total turnover compared with the prior 20 sessions.
-- tags: holiday, 假期, 节假日, weekend, 周末, cross-section, 截面, median return, 收盘中位数, breadth, 市场广度, up down ratio, 涨跌占比, turnover, 成交额, volume vs ma, 放量, 缩量, pre-holiday, 节前, post-holiday, 节后, thin trading, 缩量过节

CREATE TABLE IF NOT EXISTS analysis.holiday_study_days (
    sec_type          SMALLINT NOT NULL,         -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    scope             SMALLINT NOT NULL,         -- label code (static.label_dim 'code_scope'): 0=all 1=important 2=test 3=codes
    date              DATE     NOT NULL,         -- the trading session
    n_codes           INTEGER,                   -- codes with a valid return that session
    up_ratio          NUMERIC(10,6),             -- share of them with ret > 0
    down_ratio        NUMERIC(10,6),             -- share of them with ret < 0
    median_ret        NUMERIC(12,6),             -- median return, percent
    mean_ret          NUMERIC(12,6),             -- plain mean return, percent
    trimmed_mean_ret  NUMERIC(12,6),             -- mean return of |ret| < 20 percent codes, percent
    turnover          NUMERIC(28,4),             -- the scope's total trading amount, yuan
    amt_vs_ma20       NUMERIC(12,8),             -- turnover / prior-20-session mean turnover - 1 (signed fraction)

    CONSTRAINT pk_holiday_study_days PRIMARY KEY (sec_type, scope, date),
    CONSTRAINT chk_holiday_study_days_scope CHECK (scope IN (0, 1, 2, 3))  -- label codes: 0=all 1=important 2=test 3=codes
);

COMMENT ON TABLE  analysis.holiday_study_days IS
    'Per (sec_type, run scope, trading session): the cross-section of the scope''s codes on that session — median / mean / trimmed-mean return (percent), the share up and down, the total turnover and its gap to the prior-20-session mean. Built weekly by analysis.holiday_study (incremental by missing sessions + newest-session refresh); the holiday position of each date lives in analysis.holiday_days.';
COMMENT ON COLUMN analysis.holiday_study_days.sec_type IS
    'Security type as its static.label_dim (''sec_type'') SMALLINT code: 0 = etf, 1 = index, 2 = stock.';
COMMENT ON COLUMN analysis.holiday_study_days.scope IS
    'WHICH codes of the sec_type the cross-section aggregates over, static.label_dim (''code_scope'') SMALLINT code: 0 = all (the sec_type''s universe), 1 = important (curated importance_rank <= 1), 2 = test (the named test scope), 3 = explicit codes. The run scope is a passed argument and the row records it.';
COMMENT ON COLUMN analysis.holiday_study_days.date IS
    'The trading session.';
COMMENT ON COLUMN analysis.holiday_study_days.n_codes IS
    'Number of the scope''s codes with a valid return on the session (suspended / placeholder rows with a NULL change drop out of every figure).';
COMMENT ON COLUMN analysis.holiday_study_days.up_ratio IS
    'Share of those codes with a positive return (0..1).';
COMMENT ON COLUMN analysis.holiday_study_days.down_ratio IS
    'Share of those codes with a negative return (0..1).';
COMMENT ON COLUMN analysis.holiday_study_days.median_ret IS
    'Median (percentile_cont 0.5) of the scope''s returns on the session, in PERCENT — the robust center of the cross-section (the means are pulled by new-listing jumps).';
COMMENT ON COLUMN analysis.holiday_study_days.mean_ret IS
    'Plain mean of the scope''s returns on the session, in PERCENT.';
COMMENT ON COLUMN analysis.holiday_study_days.trimmed_mean_ret IS
    'Mean of the returns with |ret| < 20 percent on the session, in PERCENT.';
COMMENT ON COLUMN analysis.holiday_study_days.turnover IS
    'The scope''s total trading amount on the session, yuan.';
COMMENT ON COLUMN analysis.holiday_study_days.amt_vs_ma20 IS
    'turnover / mean turnover of the PRIOR 20 calendar sessions − 1, signed fraction: the 缩量 / 放量 gauge (negative = thinner than its own 20-session mean). NULL until 20 prior sessions of turnover exist.';
