
-- ----------------------------------------------------------------------------
-- Table: debt_mlf
--   ← PBoC MLF (Medium-term Lending Facility) tender
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The central bank's medium-term lending facility tenders — the size and rate of each MLF injection.
-- tags: cn macro, 中国宏观, mlf, 中期借贷便利, central bank, 央行

CREATE TABLE IF NOT EXISTS stats.debt_mlf (
    date                      DATE          NOT NULL,
    mlf_marker                SMALLINT NOT NULL DEFAULT 0
        CHECK (mlf_marker IN (0,1)),
    mlf_quantity              NUMERIC(18,4),
    mlf_rate                  NUMERIC(8,4),
    mlf_tenor_days            NUMERIC(6,1),
    mlf_tenor_label           TEXT,
    mlf_serial                TEXT,

    CONSTRAINT pk_debt_mlf PRIMARY KEY (date),
    CONSTRAINT fk_debt_mlf_date FOREIGN KEY (date) REFERENCES stats.debt_calendar(date)
);

COMMENT ON TABLE  stats.debt_mlf                     IS 'PBoC MLF (Medium-term Lending Facility, 中期借贷便利) tenders — the size and the operation rate (中标利率) of each MLF injection, one row per trading day (a day without a tender carries marker 0). The PBoC stopped announcing MLF inside the OMO transaction bulletins this repo parses after 2024-08, so no tenders are on record from 2024-09 on. mlf_quantity is in yuan (元) — the bulletin publishes 亿元, scaled ×1e8 at build time (2026-12-09 unit consolidation).';
COMMENT ON COLUMN stats.debt_mlf.mlf_marker          IS '1 if PBoC announced an MLF tender on this date; 0 otherwise.';
COMMENT ON COLUMN stats.debt_mlf.mlf_rate            IS 'The tender''s operation rate 中标利率 (%) — the MLF policy rate until the 2024-07 framework reform demoted it below the 7D OMO rate. A step series read forward-filled: the rate holds until the next tender (3.25 → 3.15 → 2.95 → 2.85 → 2.75 → 2.65 → 2.50 → 2.30 over 2020-01-15..2024-08-26). NULL on days without a tender. The anchor of the NCD−MLF funding gauge (analysis.debt_ncd_policy_spread).';
