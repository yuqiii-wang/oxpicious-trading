-- ============================================================================
--  Debt Carry & Roll-down (债券 carry 与骑乘收益) — the funding-adjusted
--  expected annual return of holding each ChinaBond treasury tenor,
--  one row per trading day: carry over the DR007 fixing, the static
--  roll-down the curve offers a one-year hold, and their sum.
--
--    Table: analysis.debt_carry
--    PK: (date) — unpartitioned (~250 rows/year; market_participation
--    precedent for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.debt_analytics (Python module). ALL INSERTs in Python.
--    Incremental by missing dates; --force truncates and regenerates.
--
--  SOURCES (read via database/sql_views/analysis/debt_analytics/
--  templates):
--      treasury — stats.debt_treasury, the nine bond tenors 1Y..30Y.
--      funding  — stats.debt_repo_fixing.fdr_007: FDR007, the CFETS
--                 11:30 fixing of the depositary-institution 7-day repo
--                 rate (银银间回购定盘利率). The repo's DR007 series —
--                 the all-day DR007 weighted average the sell-side quotes
--                 is not sourced; the two differ by a few bp.
--
--  METRIC DEFINITIONS (T = the tenor, y_T = its yield; all in %, or
--  percentage points per year — x100 = bp)
--    funding_rate   = fdr_007.
--    carry_T        = y_T − funding_rate
--                     The annual return of funding the bond at DR007,
--                     before any curve move. Negative = the tenor yields
--                     less than the money costs (an inverted front end).
--    rolldown_T     = (y_T − y_{T−1Y}) × D_mod(T)
--                     The price gain from the bond ageing one year down
--                     TODAY'S curve. y_{T−1Y} is read LINEARLY between
--                     the neighbouring published tenors (the 9Y point
--                     between 7Y and 10Y; 2Y uses the 1Y node directly) —
--                     a chord approximation of ChinaBond's Hermite curve
--                     through the same nodes. D_mod(T) = modified
--                     duration of a par bond at yield y_T, annual
--                     coupons: (1 − (1+y)^(−T)) / (y (1+y)). NOT stored
--                     for 1Y — a one-year bond has no 0Y curve point to
--                     roll to.
--    excess_return_T = carry_T + rolldown_T (for 1Y = carry_1y alone)
--                     The expected annual return over the funding cost
--                     if the curve is unchanged — the 骑乘 (ride-the-
--                     curve) payoff. NOT a forecast: a parallel up-move
--                     of ~1bp costs D_mod bp of it.
--
--    Rows exist only where the curve and the fixing are both published.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The funding-adjusted carry, curve roll-down and their sum per China treasury tenor per trading day — the expected annual return of holding each CGB tenor over the DR007 fixing under an unchanged curve.
-- tags: debt, 债券, carry, 息差, carry trade, rolldown, roll-down, 骑乘, ride the curve, 骑乘策略, duration, 久期, funding cost, 资金成本, dr007, fdr007, repo, 回购, excess return, 超额收益, yield curve, 收益率曲线, treasury, 国债, term premium, 期限溢价


CREATE TABLE IF NOT EXISTS analysis.debt_carry (
    date                DATE          NOT NULL,

    funding_rate        NUMERIC(8,4)  NOT NULL,  -- FDR007 (the DR007 fixing), %

    carry_1y            NUMERIC(10,6) NOT NULL,  -- y_1Y − funding_rate, percentage points / year
    carry_2y            NUMERIC(10,6) NOT NULL,
    carry_3y            NUMERIC(10,6) NOT NULL,
    carry_5y            NUMERIC(10,6) NOT NULL,
    carry_7y            NUMERIC(10,6) NOT NULL,
    carry_10y           NUMERIC(10,6) NOT NULL,
    carry_15y           NUMERIC(10,6) NOT NULL,
    carry_20y           NUMERIC(10,6) NOT NULL,
    carry_30y           NUMERIC(10,6) NOT NULL,

    rolldown_2y         NUMERIC(10,6) NOT NULL,  -- (y_T − y_{T−1Y}) × D_mod(T), percentage points / year
    rolldown_3y         NUMERIC(10,6) NOT NULL,
    rolldown_5y         NUMERIC(10,6) NOT NULL,
    rolldown_7y         NUMERIC(10,6) NOT NULL,
    rolldown_10y        NUMERIC(10,6) NOT NULL,
    rolldown_15y        NUMERIC(10,6) NOT NULL,
    rolldown_20y        NUMERIC(10,6) NOT NULL,
    rolldown_30y        NUMERIC(10,6) NOT NULL,

    excess_return_1y    NUMERIC(10,6) NOT NULL,  -- carry + rolldown (1Y = carry alone), percentage points / year
    excess_return_2y    NUMERIC(10,6) NOT NULL,
    excess_return_3y    NUMERIC(10,6) NOT NULL,
    excess_return_5y    NUMERIC(10,6) NOT NULL,
    excess_return_7y    NUMERIC(10,6) NOT NULL,
    excess_return_10y   NUMERIC(10,6) NOT NULL,
    excess_return_15y   NUMERIC(10,6) NOT NULL,
    excess_return_20y   NUMERIC(10,6) NOT NULL,
    excess_return_30y   NUMERIC(10,6) NOT NULL,

    CONSTRAINT pk_debt_carry PRIMARY KEY (date)
);

COMMENT ON TABLE  analysis.debt_carry IS 'Carry & roll-down per China treasury (CGB) tenor per trading day: carry = the tenor yield (stats.debt_treasury, 1Y..30Y) minus the DR007 fixing (stats.debt_repo_fixing.fdr_007), roll-down = the one-year ageing gain on the day''s curve ((y_T − y_{T−1Y}) × modified duration of a par bond), and their sum — the expected annual return over funding under an unchanged curve (the 骑乘 payoff). All in percentage points per year (x100 = bp). Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_carry.date                IS 'Trading date (one row per date where both stats.debt_treasury and stats.debt_repo_fixing are published).';
COMMENT ON COLUMN analysis.debt_carry.funding_rate        IS 'The funding cost: FDR007, the CFETS 11:30 fixing of the 7-day depositary-institution repo rate (stats.debt_repo_fixing.fdr_007) — the repo''s DR007 series; the all-day DR007 weighted average is not sourced. %.';
COMMENT ON COLUMN analysis.debt_carry.carry_1y           IS 'Carry = y_1Y − funding_rate, percentage points per year (x100 = bp): the annual return of funding a 1Y CGB in 7-day repo before any curve move. Negative = the bond yields less than the money costs.';
COMMENT ON COLUMN analysis.debt_carry.carry_2y           IS 'Carry = y_2Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_3y           IS 'Carry = y_3Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_5y           IS 'Carry = y_5Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_7y           IS 'Carry = y_7Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_10y          IS 'Carry = y_10Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_15y          IS 'Carry = y_15Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_20y          IS 'Carry = y_20Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.carry_30y          IS 'Carry = y_30Y − funding_rate, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_2y        IS 'Roll-down = (y_2Y − y_1Y) × D_mod(2Y): the annualized price gain from the bond ageing one year down today''s curve, percentage points per year. D_mod = modified duration of a par bond at the tenor yield (annual coupons). Positive on an upward-sloping segment. The one-year-shorter yield is read linearly between the neighbouring published tenors (a chord approximation of ChinaBond''s Hermite curve). No 1Y column — a one-year bond has no 0Y curve point to roll to.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_3y        IS 'Roll-down = (y_3Y − y_2Y) × D_mod(3Y), percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_5y        IS 'Roll-down = (y_5Y − y_4Y) × D_mod(5Y), percentage points per year; y_4Y is linearly interpolated between the 3Y and 5Y nodes.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_7y        IS 'Roll-down = (y_7Y − y_6Y) × D_mod(7Y), percentage points per year; y_6Y linearly interpolated between 5Y and 7Y.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_10y       IS 'Roll-down = (y_10Y − y_9Y) × D_mod(10Y), percentage points per year; y_9Y linearly interpolated between 7Y and 10Y.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_15y       IS 'Roll-down = (y_15Y − y_14Y) × D_mod(15Y), percentage points per year; y_14Y linearly interpolated between 10Y and 15Y.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_20y       IS 'Roll-down = (y_20Y − y_19Y) × D_mod(20Y), percentage points per year; y_19Y linearly interpolated between 15Y and 20Y.';
COMMENT ON COLUMN analysis.debt_carry.rolldown_30y       IS 'Roll-down = (y_30Y − y_29Y) × D_mod(30Y), percentage points per year; y_29Y linearly interpolated between 20Y and 30Y.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_1y   IS 'Expected annual return over the funding cost under an unchanged curve = carry + roll-down; percentage points per year. For 1Y = carry_1y alone (no roll-down). NOT a forecast: a parallel ~1bp up-move costs D_mod bp of it.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_2y   IS 'carry_2y + rolldown_2y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_3y   IS 'carry_3y + rolldown_3y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_5y   IS 'carry_5y + rolldown_5y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_7y   IS 'carry_7y + rolldown_7y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_10y  IS 'carry_10y + rolldown_10y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_15y  IS 'carry_15y + rolldown_15y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_20y  IS 'carry_20y + rolldown_20y, percentage points per year.';
COMMENT ON COLUMN analysis.debt_carry.excess_return_30y  IS 'carry_30y + rolldown_30y, percentage points per year.';
