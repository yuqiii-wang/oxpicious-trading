-- ============================================================================
--  Watch List — strategy.watch_list
--  The Portfolio page's user-curated code list: ONE row per (sec_type,
--  code) the reader ticked on the Portfolio list (the "Watch" column's
--  checkbox). The Strategy → Portfolio nav's Watch List row switches the
--  page between All (the full classified universe, tick column marks the
--  members) and Selected (ONLY these rows, ranked as their own peer
--  group through the sql_views strategy/portfolio performance template's
--  watched_only arg).
--
--  A pure user list — no pipeline writes it, no mode axis (the read side
--  joins strategy.portfolio_performance under the requested
--  portfolio_mode). Rows are never auto-pruned: an un-tick deletes the
--  row; a security leaving the classified universe simply stops matching
--  the read-side join.
--
--  Small table (a handful of rows) — NOT hash-partitioned.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Schema + grants (mirrors portfolio_performance.sql; idempotent so this
--  file can run standalone).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The reader's hand-picked watch list of securities on the Portfolio page — the codes ticked on the performance list that the Watch List Selected mode shows as its own ranked peer group.
-- tags: watch list, 自选列表, watchlist, 自选, portfolio, 组合, selection, 选定, reference, 参考

CREATE SCHEMA IF NOT EXISTS strategy;

GRANT USAGE ON SCHEMA strategy TO public;
GRANT USAGE ON SCHEMA strategy TO anon;
GRANT USAGE ON SCHEMA strategy TO authenticated;
GRANT USAGE ON SCHEMA strategy TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON TABLES TO public;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON SEQUENCES TO public;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT SELECT ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON TABLES TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT USAGE, SELECT ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT USAGE, SELECT ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON SEQUENCES TO service_role;

GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA strategy TO postgres;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA strategy TO postgres;

-- ----------------------------------------------------------------------------
--  Table: strategy.watch_list
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS strategy.watch_list (
    sec_type    TEXT          NOT NULL DEFAULT 'index'
        CHECK (sec_type IN ('index', 'etf', 'stock', 'debt')),
    code        TEXT          NOT NULL,
    added_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_watch_list
        PRIMARY KEY (sec_type, code)
);

COMMENT ON TABLE  strategy.watch_list IS
    'The Portfolio page''s user-curated watch list: one row per ticked (sec_type, code). The Watch List Selected mode reads its rows through the performance view''s watched_only arg.';
COMMENT ON COLUMN strategy.watch_list.sec_type IS
    'Security universe: index / etf / stock / debt (mirrors portfolio_performance.sec_type).';
COMMENT ON COLUMN strategy.watch_list.code IS
    'Security code (index/etf bare, stock suffixed, debt curve_<tenor>).';
COMMENT ON COLUMN strategy.watch_list.added_at IS
    'When the code was ticked onto the list (re-ticking refreshes it).';
