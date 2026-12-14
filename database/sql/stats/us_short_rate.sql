-- ----------------------------------------------------------------------------
-- Table: us_short_rate
--   ← US overnight rates (wide: the market overnight rate + the Fed's
--     administered policy rate on one date-grain row)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: US overnight rates per day — SOFR, the secured overnight financing rate the NY Fed publishes from repo transactions, beside IORB, the Fed's administered interest-on-reserve-balances policy rate.
-- tags: SOFR, IORB, overnight rate, 隔夜利率, secured overnight financing rate, 担保隔夜融资利率, interest on reserve balances, 准备金利率, fed funds corridor, 联邦基金利率走廊, repo, 回购, policy rate, 政策利率, rates, 利率

CREATE TABLE IF NOT EXISTS stats.us_short_rate (
    date                      DATE          NOT NULL,
    -- SOFR (NY Fed reference rate, published ~08:00 ET next business day)
    sofr                      NUMERIC(8,4),
    -- SOFR volume-weighted price percentiles (%)
    sofr_p1                   NUMERIC(8,4),
    sofr_p25                  NUMERIC(8,4),
    sofr_p75                  NUMERIC(8,4),
    sofr_p99                  NUMERIC(8,4),
    -- SOFR transaction volume (USD billions)
    sofr_volume_bn            NUMERIC(12,3),
    -- IORB (Fed administered rate; FRED series from 2021-07-29, when
    -- IOER/IOERR consolidated into the single IORB)
    iorb                      NUMERIC(8,4),
    -- derived in builds.us_macro (the term-spread precedent): market rate
    -- minus administered rate — the corridor's inside/outside stress read
    sofr_iorb_spread          NUMERIC(8,4),

    CONSTRAINT pk_us_short_rate PRIMARY KEY (date),
    CONSTRAINT fk_us_short_rate_date FOREIGN KEY (date) REFERENCES stats.us_macro_identity(date)
);

COMMENT ON TABLE  stats.us_short_rate             IS 'US overnight rates, wide date grain: SOFR (the NY Fed secured overnight financing rate — the market overnight benchmark built from tri-party + DVP repo) beside IORB (the Fed''s administered interest-on-reserve-balances rate, constant between FOMC moves). All rate columns in % (x100 = bp); sofr_volume_bn in USD billions. SOFR history from 2018-04-03 (NY Fed), IORB from 2021-07-29 (the IOER/IOERR consolidation) — NULL before each series starts. Source downloads/macro/us_short_rate (NY Fed markets API primary; FRED SOFR/IORB failover), built by builds.us_macro.';
COMMENT ON COLUMN stats.us_short_rate.sofr        IS 'SOFR (%) — the day''s volume-weighted median repo rate; the effective overnight market rate the Fed steers toward IORB. The SOFR−IORB gap widening above the corridor prices money-market stress (the 2019 repo-squeeze read).';
COMMENT ON COLUMN stats.us_short_rate.sofr_p1     IS 'SOFR 1st percentile (%) — NY Fed publishes it to flag the transaction dispersion below the volume-weighted median.';
COMMENT ON COLUMN stats.us_short_rate.sofr_p25    IS 'SOFR 25th percentile (%).';
COMMENT ON COLUMN stats.us_short_rate.sofr_p75    IS 'SOFR 75th percentile (%).';
COMMENT ON COLUMN stats.us_short_rate.sofr_p99    IS 'SOFR 99th percentile (%) — the stressed tail of the day''s repo trades.';
COMMENT ON COLUMN stats.us_short_rate.sofr_volume_bn IS 'SOFR daily transaction volume (USD billions) — the depth behind the rate; thin volume + a wide p1/p99 band = fragile funding.';
COMMENT ON COLUMN stats.us_short_rate.iorb        IS 'IORB (%) — the Fed''s administered rate on reserve balances, the corridor''s floor anchor; a policy STEP (constant between FOMC decisions), not a market fixing.';
COMMENT ON COLUMN stats.us_short_rate.sofr_iorb_spread IS 'SOFR − IORB (percentage points, computed in builds.us_macro — never in the API): positive = the market rate sitting at/above the administered rate (corridor floor holding); a persistent positive gap flags reserve scarcity.';
