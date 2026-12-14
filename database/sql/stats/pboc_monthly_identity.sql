-- ============================================================================
--  PBoC Monthly Statistics - Shared Identity
--  Source: the PBoC 调查统计司 statistics tables (pbc.gov.cn
--          /diaochatongjisi — 社会融资规模 shrzgm + 货币统计概览 hbtjgl),
--          downloaded by downloads.macro.pboc.stats into
--          temps/pboc_stats/pboc_stats_{slug}_{year}.csv
--  Split into: pboc_monthly_identity (this file), pboc_afre_flow,
--          pboc_afre_stock, pboc_official_reserve,
--          pboc_depository_corp_survey, pboc_overseas_rmb_assets
--  Reconstruct via: stats.v_pboc_monthly (see 99_reconstruct_views.sql)
--
--  Identity is DATE-ONLY at the MONTH-END grain (the us_macro_identity
--  shape): one row per calendar month-end that any of the five PBoC
--  statistics tables carries. It is the family's CALENDAR — never the
--  proof that a leaf is loaded (the 2026-11-28 debt lesson: each leaf is
--  diffed against its OWN table's dates).
--
--  Coverage: 2020-01 month-end → the latest published month. Each table
--  publishes around the 10th–15th of the following month and is revised
--  in later releases; the overseas-holdings table lags the others by
--  about a month.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Table: pboc_monthly_identity
--   Identity core (PK) for the five PBoC monthly statistics sub-tables
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Which month-ends carry PBoC monthly statistics — the shared date identity for the PBoC's social financing, money and credit, official reserve and overseas RMB holdings tables.
-- tags: cn macro, 中国宏观, pboc, 央行, monthly statistics, 月度统计, identity, 标识, reference, 参考, social financing, 社会融资, money supply, 货币供应量, official reserve assets, 官方储备, month end, 月末

CREATE TABLE IF NOT EXISTS stats.pboc_monthly_identity (
    date                      DATE          NOT NULL,

    CONSTRAINT pk_pboc_monthly_identity PRIMARY KEY (date)
);

COMMENT ON TABLE  stats.pboc_monthly_identity     IS 'PBoC monthly statistics identity: one row per calendar MONTH-END that any of the five PBoC statistics tables carries (stats.pboc_afre_flow, stats.pboc_afre_stock, stats.pboc_official_reserve, stats.pboc_depository_corp_survey, stats.pboc_overseas_rmb_assets). Source downloads.macro.pboc.stats (pbc.gov.cn 调查统计司), built by builds.pboc_stats. The family CALENDAR only — never the proof a leaf is loaded.';
COMMENT ON COLUMN stats.pboc_monthly_identity.date IS 'Calendar month-end (the last day of the month the figures describe), not a trading session.';
