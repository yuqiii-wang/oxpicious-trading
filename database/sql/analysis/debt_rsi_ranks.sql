-- ============================================================================
--  Debt RSI History Ranks (利率RSI历史排名) — per ChinaBond yield series
--  per published session: the ordinal rank of each Wilder yield-RSI
--  window (yrsi_30, yrsi_25, yrsi_6 — the debt short-term signal rule's
--  windows; 6 added 2026-12-02, user-directed "rsi 6 should also be
--  present") WITHIN THE SERIES' OWN TRAILING 1260-ROW (5y lookback cap,
--  2026-12-15; was the FULL RSI HISTORY) window ending at the session
--  (every session whose yrsi_<w> is non-null in it). Mirrors
--  analysis.mov_ave_rsi_ranks for the debt yield series registry:
--    rank 1 = the trailing window's highest yield-RSI reading for the
--    window, N = the lowest (earlier session breaks ties).
--  Ranks are DENSE 1..N, so MAX(rank) per (curve, tenor, window) equals
--  the trailing window's ranked-session count and a UI "top pct%" split
--  (pct/2 at each
--  end) cuts at rank <= ceil(pct/2 * MAX(rank)) (yield stretched HIGH =
--  bond price LOW) and rank > MAX(rank) - ceil(pct/2 * MAX(rank)) (yield
--  stretched LOW = bond price HIGH).
--
--    Table: analysis.debt_rsi_ranks
--    PK: (curve, tenor, date) — unpartitioned (~100 series x ~1600
--    sessions; the analysis.debt_* unpartitioned precedent)
--
--  POPULATION & WHOLESALE REBUILD
--    analysis.debt_analytics (Python module, steps/roof_floor.py —
--    computed from the same in-memory rule panel as
--    analysis.debt_roof_floor_lines, no extra RSI recomputation).
--    ALL INSERTs in Python. Every stored rank can shift whenever a new
--    session lands anywhere in the series' history, so DebtTableWriter
--    rebuilds the table WHOLESALE (DELETE + COPY) on every run (the
--    analysis.mov_ave_rsi_ranks and analysis.debt_yield_streaks
--    precedent); --force truncates + regenerates like the rest.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Per-series ordinal history ranks of the ChinaBond yield Wilder-RSI windows (30 primary / 25 secondary / 6 fastest / 60 and 90 the long windows) — rank 1 = highest yield-RSI in the series' own history, N = lowest, dense 1..N so any top/bottom percentage split cuts cleanly at read time; rebuilt wholesale per run by analysis.debt_analytics.
-- tags: debt, 债券, rsi, rsi6, rank, 排名, history percentile, 历史分位, yield, 收益率, cgb, 国债, credit curve, 信用债, short term, 短期

CREATE TABLE IF NOT EXISTS analysis.debt_rsi_ranks (
    curve           TEXT        NOT NULL,  -- static.debt_classification.code ('cgb' + the 12 credit keys)
    tenor           SMALLINT    NOT NULL,  -- 'bond_tenor' label code (ascending maturity; every published tenor)
    date            DATE        NOT NULL,  -- the published interbank session

    -- Per-series yield-RSI history rank per window: 1 = highest yrsi_<w>
    -- of the series' own history, N = lowest (earlier session wins ties);
    -- NULL where that window's yrsi_<w> is NULL.
    rank_yrsi_30    INTEGER,
    rank_yrsi_25    INTEGER,
    rank_yrsi_6     INTEGER,
    -- The LONG windows (2026-12-16, user-directed "study ma spread stats
    -- audit such as rsi and trend etc … re-adjust the time … for debt is
    -- less volatile" — the debt-window study
    -- temp_scripts/debt_stm_stats_study_2026-12-16.py: the recent-high
    -- entries at RSI(60)/(90) carry the debt edge; same rank shape).
    rank_yrsi_60    INTEGER,
    rank_yrsi_90    INTEGER,

    CONSTRAINT pk_debt_rsi_ranks PRIMARY KEY (curve, tenor, date)
);

CREATE INDEX IF NOT EXISTS idx_debt_rsi_ranks_series
    ON analysis.debt_rsi_ranks (curve, tenor, date);

COMMENT ON TABLE  analysis.debt_rsi_ranks              IS 'Per-series ChinaBond yield-RSI history ranks (Wilder RSI 30 primary / 25 secondary / 6 fastest / 60 + 90 the long windows of the 2026-12-16 debt-window study): ordinal rank of each session''s yrsi_<w> within the (curve, tenor) series'' own trailing-1260-row window — 1 = highest yield-RSI (yield stretched high / bond low), N = lowest (earlier session wins ties), dense 1..N so MAX(rank) is the count of ranked sessions and any top/bottom percentage split cuts at ceil(pct/2 * MAX(rank)). Mirrors analysis.mov_ave_rsi_ranks; rebuilt wholesale (DELETE + COPY) on every run by analysis.debt_analytics (steps/roof_floor.py).';
COMMENT ON COLUMN analysis.debt_rsi_ranks.curve        IS 'The yield series'' curve — static.debt_classification.code (''cgb'' or a ChinaBond credit-curve key).';
COMMENT ON COLUMN analysis.debt_rsi_ranks.tenor        IS 'The series'' tenor — the ''bond_tenor'' label code (static.label_dim; ascending maturity 0..31 plus composite mean buckets 32 all / 33 short (<= 1y) / 34 long (> 1y)).';
COMMENT ON COLUMN analysis.debt_rsi_ranks.date         IS 'The published interbank session.';
COMMENT ON COLUMN analysis.debt_rsi_ranks.rank_yrsi_30 IS 'Ordinal rank of yrsi_30 within the (curve, tenor) series'' own trailing-1260-row (5y lookback cap) yrsi_30 window: 1 = highest, N = lowest, earlier session wins ties; NULL where yrsi_30 is NULL. Dense 1..N.';
COMMENT ON COLUMN analysis.debt_rsi_ranks.rank_yrsi_25 IS 'Ordinal rank of yrsi_25 within the (curve, tenor) series'' own trailing-1260-row (5y lookback cap) yrsi_25 window: 1 = highest, N = lowest, earlier session wins ties; NULL where yrsi_25 is NULL. Dense 1..N.';
COMMENT ON COLUMN analysis.debt_rsi_ranks.rank_yrsi_6  IS 'Ordinal rank of yrsi_6 within the (curve, tenor) series'' own trailing-1260-row (5y lookback cap) yrsi_6 window: 1 = highest, N = lowest, earlier session wins ties; NULL where yrsi_6 is NULL. Dense 1..N.';
COMMENT ON COLUMN analysis.debt_rsi_ranks.rank_yrsi_60 IS 'Ordinal rank of yrsi_60 within the (curve, tenor) series'' own trailing-1260-row (5y lookback cap) yrsi_60 window: 1 = highest, N = lowest, earlier session wins ties; NULL where yrsi_60 is NULL. Dense 1..N. The LONG window of the 2026-12-16 debt-window study.';
COMMENT ON COLUMN analysis.debt_rsi_ranks.rank_yrsi_90 IS 'Ordinal rank of yrsi_90 within the (curve, tenor) series'' own trailing-1260-row (5y lookback cap) yrsi_90 window: 1 = highest, N = lowest, earlier session wins ties; NULL where yrsi_90 is NULL. Dense 1..N. The LONGEST window of the 2026-12-16 debt-window study.';
