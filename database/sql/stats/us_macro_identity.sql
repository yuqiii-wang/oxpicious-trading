-- ============================================================================
--  US Macro Daily - Split Tables
--  Sources: US Treasury daily par yield curve CSVs
--           (downloads/macro/ustreasury, home.treasury.gov
--           /resource-center/data-chart-center/interest-rates/
--           daily-treasury-rates.csv/<year>/all, no auth);
--           US equity index daily bars (downloads/macro/us_index,
--           eastmoney push2his kline API — SPX / NDX = NASDAQ Composite /
--           DJIA; OHLC + volume. Russell 2000 deferred 2026-11-28: the
--           source carries no RUT and no other host is reachable).
--  Split into: us_macro_identity, us_treasury, us_index
--  Reconstruct via: v_us_treasury_daily view (see 99_reconstruct_views.sql;
--  the (code, date)-grained us_index reads directly — the
--  debt_credit_curve precedent)
--
--  Identity is DATE-ONLY (the debt_calendar shape, not macro_identity's
--  (code, date) shape): the equity side is a closed three-code set and the
--  curve side is date-grained, so one row per US business day that carries
--  any US macro data. The index codes are documented here and in
--  us_index; display labels live with the UI series consts.
--
--  Coverage: US business days (banking days — the treasury curve's
--  publication calendar). Bond-only days (Columbus Day / Veterans Day,
--  Good Friday half session) carry curve yields with NULL index bars.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Table: us_macro_identity
--   Identity core (PK) for all US macro sub-tables
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Which US business days carry US macro data — the shared date identity for the US Treasury yield curve and the US equity index daily bars.
-- tags: us macro, 美国宏观, treasury, 美债, yield curve, 收益率曲线, equity index, 股指, identity, 标识, reference, 参考

CREATE TABLE IF NOT EXISTS stats.us_macro_identity (
    date                      DATE          NOT NULL,

    CONSTRAINT pk_us_macro_identity PRIMARY KEY (date)
);

COMMENT ON TABLE  stats.us_macro_identity          IS 'US macro daily identity: one row per US business day. PK shared by all US macro sub-tables (stats.us_treasury curve, stats.us_index bars). Sources: US Treasury daily par yield curve CSVs (downloads/macro/ustreasury → home.treasury.gov), US equity index daily bars (downloads/macro/us_index → sina US_MinKService.getDailyK; replaces eastmoney push2his blocked 2026-12-01), and US Dollar Index DXY (downloads/macro/usd_index → six sina forex pair klines + ICE formula).';
COMMENT ON COLUMN stats.us_macro_identity.date     IS 'US business day (banking-day calendar — the Treasury''s publication calendar), not the China trading calendar.';
