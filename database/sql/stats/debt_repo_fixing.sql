
-- ----------------------------------------------------------------------------
-- Table: debt_repo_fixing
--   ← ChinaMoney repo fixing rates (回购定盘利率), wide: one column per fixing
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The daily interbank repo fixing rates (回购定盘利率) — FR whole-market and FDR depositary-institution-only fixings at overnight / 1-week / 2-week, the money-market funding gauge anchored on the OMO policy rate.
-- tags: debt, 债券, repo fixing, 回购定盘利率, FR, FDR, DR007, R007, 资金面, funding, money market, 货币市场, interbank, 银行间, rates, 利率

CREATE TABLE IF NOT EXISTS stats.debt_repo_fixing (
    date                      DATE          NOT NULL,
    fr_001                    NUMERIC(8,4),
    fr_007                    NUMERIC(8,4),
    fr_014                    NUMERIC(8,4),
    fdr_001                   NUMERIC(8,4),
    fdr_007                   NUMERIC(8,4),
    fdr_014                   NUMERIC(8,4),

    CONSTRAINT pk_debt_repo_fixing PRIMARY KEY (date),
    CONSTRAINT fk_debt_repo_fixing_date FOREIGN KEY (date) REFERENCES stats.debt_calendar(date)
);

COMMENT ON TABLE  stats.debt_repo_fixing             IS 'ChinaMoney (中国货币网) repo fixing rates 回购定盘利率, all in % — the CFETS 11:30 fixings each trading day. FR = 银行间回购定盘利率 (whole interbank market incl. non-bank institutions, the R-side gauge); FDR = 银银间回购定盘利率 (depositary institutions only, the DR-side gauge). FDR007 is the DR007 fixing the PBoC anchors around the 7-day OMO policy rate since the 2024-07 framework reform; FR007 is the IRS floating-leg benchmark. Built by builds.bond from temps/chinamoney/frr_his_*.csv (downloads.bond.chinamoney).';
COMMENT ON COLUMN stats.debt_repo_fixing.fr_001      IS 'FR001 fixing (%): overnight repo fixing, whole interbank market — the tightest day-to-day funding-stress pulse.';
COMMENT ON COLUMN stats.debt_repo_fixing.fr_007      IS 'FR007 fixing (%): 7-day repo fixing, whole interbank market — the IRS floating-leg benchmark; sustained levels above the 7d OMO rate (stats.debt_omo.omo_rate) signal tight funding.';
COMMENT ON COLUMN stats.debt_repo_fixing.fr_014      IS 'FR014 fixing (%): 14-day repo fixing, whole interbank market — the cross-quarter/cross-holiday window.';
COMMENT ON COLUMN stats.debt_repo_fixing.fdr_001     IS 'FDR001 fixing (%): overnight repo fixing, depositary institutions only — the DR001 fixing.';
COMMENT ON COLUMN stats.debt_repo_fixing.fdr_007     IS 'FDR007 fixing (%): 7-day repo fixing, depositary institutions only — the DR007 fixing, THE PBoC operational-target gauge (should sit around the 7d OMO policy rate); the FR007−FDR007 gap prices non-bank funding friction.';
COMMENT ON COLUMN stats.debt_repo_fixing.fdr_014     IS 'FDR014 fixing (%): 14-day repo fixing, depositary institutions only — the DR-side cross-quarter window.';
