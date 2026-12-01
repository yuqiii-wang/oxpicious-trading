-- ============================================================================
--  Debt Daily - Split Tables
--  Original: single debt table from schema.sql (pre-split)
--  Split into: debt_calendar, debt_identity, debt_omo, debt_repo,
--              debt_outright_repo, debt_mlf, debt_shibor, debt_treasury
--  Reconstruct via: v_debt_daily view (see 99_reconstruct_views.sql)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Table: debt_calendar
--   The debt family's SESSION CALENDAR — the date identity every
--   date-keyed debt sub-table FKs to. Split out of debt_identity on
--   2026-11-29, when that table became the per-curve (code, date)
--   identity of the ChinaBond yield curves.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Which interbank sessions carry debt-market data — the shared trading calendar under all debt rate and liquidity tables.
-- tags: debt, 债券, rates, 利率, calendar, 交易日历, trading day, 交易日, session, identity, 标识, reference, 参考

CREATE TABLE IF NOT EXISTS stats.debt_calendar (
    date                      DATE          NOT NULL,
    CONSTRAINT pk_debt_calendar PRIMARY KEY (date)
);

COMMENT ON TABLE  stats.debt_calendar                IS 'Debt daily session calendar: one row per published interbank session — the family''s trading calendar. PK shared by all date-keyed debt sub-tables (debt_omo, debt_repo, debt_outright_repo, debt_mlf, debt_lpr, debt_shibor, debt_repo_fixing, debt_treasury, debt_credit_curve). Advanced by ANY debt source (the PBoC''s bulletins, SHIBOR, the repo fixings, ChinaBond''s curves, LPR): it says which sessions exist, never that a leaf is loaded (each leaf diffs its own dates — builds/bond/incremental.py). Also carries the 调休 make-up weekends the interbank market works and the year-end valuation days only ChinaBond publishes. Until 2026-11-29 this role was stats.debt_identity, which now records the yield curves'' per-session coverage.';
