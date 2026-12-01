-- ============================================================================
--  Debt NCD-vs-Policy Spread (同业存单 − 政策利率 利差) — the bank
--  funding-liquidity gauge, one row per trading day: the 1Y ChinaBond
--  NCD (同业存单) yield curves by rating against the two PBoC policy
--  rates they are read against — the MLF operation rate (the classic
--  gauge) and the 7-day OMO reverse-repo rate (the main policy rate
--  since the 2024-07 framework reform, and the anchor the MLF leg
--  hands over to).
--
--    Table: analysis.debt_ncd_policy_spread
--    PK: (date) — unpartitioned (~250 rows/year; market_participation
--    precedent for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.debt_analytics (Python module). ALL INSERTs in Python.
--    Incremental by missing dates; --force truncates and regenerates.
--
--  SOURCES (read via database/sql_views/analysis/debt_analytics/
--  templates):
--      ncd     — stats.debt_credit_curve: the three NCD curves
--                (ncd_aaa / ncd_aa_plus / ncd_aa) at the 1Y tenor.
--      mlf     — stats.debt_mlf.mlf_rate: the MLF operation rate on
--                each tender day.
--      omo     — stats.debt_omo: the 7D reverse-repo operation rate on
--                each 7D operation day (the 7D leg; the 14D
--                cross-period legs carry their own 7D+~15bp rate and
--                are skipped).
--      calendar— stats.debt_calendar dates.
--
--  METRIC DEFINITIONS (all in %, spreads in percentage points,
--  x100 = bp)
--    ncd_*_1y       = the published 1Y NCD curve yield by rating.
--    mlf_rate       = the MLF operation rate on the date — a STEP: the
--                     rate of the latest SINGLE-RATE MLF tender on
--                     record, carried forward until the next one and at
--                     most 62 calendar days (the monthly cadence + grace);
--                     past that the rate is unknown and the column is
--                     NULL. "On record" = stats.debt_mlf.mlf_rate plus
--                     the module's verified schedule of the six
--                     single-rate tenders the OMO bulletins stopped
--                     carrying (analysis/debt_analytics/config.py
--                     MLF_TENDER_SCHEDULE: 2024-09-25 .. 2025-02-25, all
--                     2.00%). MLF became a fixed-quantity MULTIPLE-PRICE
--                     (美式) tender from 2025-03-25 — no single rate
--                     exists after 2025-02-25, so the column ends there
--                     BY DESIGN.
--    omo_rate_7d    = the 7D OMO policy rate on the date — the same
--                     step over the 7D operation days. NULL before the
--                     first 7D operation (2020-02-03). From 2026-11 the
--                     PBoC moved the main policy rate to the daily
--                     overnight reverse repo and made the 7D operation
--                     multiple-price, so this step ends when its last
--                     published 7D observation expires.
--    ncd_spread_mlf_<rating> = ncd_<rating>_1y − mlf_rate
--                     BELOW ZERO = 1Y AAA NCD funded cheaper than the
--                     central bank's 1Y window — ample "long money"
--                     (宽流动性 / 资产荒); ABOVE ZERO = banks paying up
--                     for term funding (负债端收紧), the 2020-09 / 2023-
--                     Q4 stress signature.
--    ncd_spread_omo_<rating> = ncd_<rating>_1y − omo_rate_7d
--                     The same reading off the 7D OMO rate — the main
--                     policy rate since the 2024-07 reform and the
--                     gauge's continuing leg after the MLF one ends.
--
--    Rows exist only where the three NCD 1Y curves are published.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The 1Y NCD (同业存单) yield by rating against the PBoC MLF operation rate and 7-day OMO policy rate per trading day — the bank term-funding liquidity gauge and its spreads.
-- tags: debt, 债券, ncd, 同业存单, certificate of deposit, mlf, 中期借贷便利, omo, 逆回购, policy rate, 政策利率, funding gauge, 流动性, 资金面, bank liability, 银行负债, 资产荒, spread, 利差, liquidity, rates, 利率, central bank, 央行


CREATE TABLE IF NOT EXISTS analysis.debt_ncd_policy_spread (
    date                    DATE          NOT NULL,

    ncd_aaa_1y              NUMERIC(8,4)  NOT NULL,  -- 1Y NCD yield, AAA curve, %
    ncd_aa_plus_1y          NUMERIC(8,4)  NOT NULL,  -- 1Y NCD yield, AA+ curve, %
    ncd_aa_1y               NUMERIC(8,4)  NOT NULL,  -- 1Y NCD yield, AA curve, %
    mlf_rate                NUMERIC(8,4),            -- MLF operation rate carried forward (step), %; NULL when unknown
    omo_rate_7d             NUMERIC(8,4),            -- 7D OMO policy rate carried forward (step), %

    ncd_spread_mlf_aaa      NUMERIC(10,6),           -- ncd_aaa_1y − mlf_rate, percentage points
    ncd_spread_mlf_aa_plus  NUMERIC(10,6),           -- ncd_aa_plus_1y − mlf_rate
    ncd_spread_mlf_aa       NUMERIC(10,6),           -- ncd_aa_1y − mlf_rate
    ncd_spread_omo_aaa      NUMERIC(10,6),           -- ncd_aaa_1y − omo_rate_7d, percentage points
    ncd_spread_omo_aa_plus  NUMERIC(10,6),           -- ncd_aa_plus_1y − omo_rate_7d
    ncd_spread_omo_aa       NUMERIC(10,6),           -- ncd_aa_1y − omo_rate_7d

    CONSTRAINT pk_debt_ncd_policy_spread PRIMARY KEY (date)
);

COMMENT ON TABLE  analysis.debt_ncd_policy_spread IS 'The bank term-funding liquidity gauge per trading day: the 1Y ChinaBond NCD (同业存单) yield curves by rating (stats.debt_credit_curve ncd_aaa / ncd_aa_plus / ncd_aa at the 1Y tenor) against the PBoC''s two policy rates — the MLF operation rate (stats.debt_mlf.mlf_rate, carried forward as a step; the classic NCD−MLF gauge) and the 7D OMO reverse-repo rate (stats.debt_omo, the main policy rate since 2024-07) — with the six spreads in percentage points (x100 = bp). Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.date                  IS 'Trading date (one row per date where the three NCD 1Y curves are published).';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_aaa_1y            IS '1Y yield of 中债商业银行同业存单收益率曲线(AAA), %.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_aa_plus_1y        IS '1Y yield of 中债商业银行同业存单收益率曲线(AA＋), %.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_aa_1y             IS '1Y yield of 中债商业银行同业存单收益率曲线(AA), %.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.mlf_rate              IS 'MLF operation rate on the date — a STEP: the latest SINGLE-RATE MLF tender on record (stats.debt_mlf.mlf_rate plus the module''s verified schedule of the six single-rate tenders the OMO bulletins stopped carrying, 2024-09-25..2025-02-25 at 2.00%), carried forward until the next one and at most 62 calendar days, then NULL (unknown). MLF is a multiple-price (美式) tender since 2025-03-25 — no single rate exists after 2025-02-25, so the column ends there by design.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.omo_rate_7d           IS '7D OMO reverse-repo policy rate on the date — the same step over the 7D operation days (stats.debt_omo, 7D leg only), %. NULL before the first 7D operation (2020-02-03); ends when the last published 7D rate expires (the PBoC moved the main policy rate to the overnight reverse repo in 2026-11).';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_spread_mlf_aaa    IS 'ncd_aaa_1y − mlf_rate, percentage points (x100 = bp). BELOW ZERO = 1Y AAA NCD funded inside the central bank''s 1Y window — ample long money (宽流动性 / 资产荒); ABOVE ZERO = banks paying up for term funding (the 2020-09 / 2023-Q4 / 2025-02 stress signature). NULL where mlf_rate is.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_spread_mlf_aa_plus IS 'ncd_aa_plus_1y − mlf_rate, percentage points.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_spread_mlf_aa     IS 'ncd_aa_1y − mlf_rate, percentage points.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_spread_omo_aaa    IS 'ncd_aaa_1y − omo_rate_7d, percentage points: the same gauge off the 7D OMO policy rate — the main policy rate since the 2024-07 reform and the gauge''s continuing leg after the single-rate MLF record ends (2025-02). The 1Y term-funding premium over the policy anchor: it widens when banks bid up for year money (2020 / 2023-Q4), narrows under ample liquidity (single digits to ~20bp since 2024-09).';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_spread_omo_aa_plus IS 'ncd_aa_plus_1y − omo_rate_7d, percentage points.';
COMMENT ON COLUMN analysis.debt_ncd_policy_spread.ncd_spread_omo_aa     IS 'ncd_aa_1y − omo_rate_7d, percentage points.';
