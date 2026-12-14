-- ----------------------------------------------------------------------------
--  View: stats.v_cn_macro_series — the CN macro series in the (code, date)
--  price-row contract. The CN macro series are the L1 sector CN 中国宏观 of
--  stats.macro_classification: what the PBoC DOES and PUBLISHES — never a
--  market-traded price. Derived from the five date-grain PBoC policy tables
--  and the five month-end PBoC statistics tables (since 2026-12-05):
--    stats.debt_omo            — omo_rate / omo_rate_1d (%),
--                                omo_quantity / omo_quantity_1d (元)
--    stats.debt_repo           — repo_net_injection / repo_cumulative (元)
--    stats.debt_outright_repo  — outright_repo_quantity (元)
--    stats.debt_mlf            — mlf_rate (%) / mlf_quantity (元)
--    stats.debt_lpr            — lpr_1y / lpr_5y (%)
--    stats.pboc_afre_flow      — afre_flow + its ten components (元)
--    stats.pboc_afre_stock     — afre_stock (元) / afre_stock_growth_pct (%)
--    stats.pboc_official_reserve — reserve_* (亿美元; reserve_gold_10k_oz in
--                                万盎司) — the USD-denominated series only
--    stats.pboc_depository_corp_survey — m0 / m1 / m2 / quasi_money (元),
--                                the *_yoy_pct (%), domestic_credit, the
--                                claims_* and net_foreign_assets (元)
--    stats.pboc_overseas_rmb_assets — overseas_* (元)
--
--  ONE branch per series — the series code IS its source column, and this
--  view is the SINGLE home of the CN series' physical definition: every
--  macro consumer reads it instead of re-enumerating the PBoC columns —
--    • stats.v_macro_series_identity (the (date, code, name) identity shape
--      of the analysis.mov_ave* family's macro run scope),
--    • the mov_ave_spread source fetch + OHLC-step price source
--      (analysis/mov_ave_spread),
--    • the MA-spread chart source (GET /api/analysis/mov-ave-spread/chart),
--    • the classification coverage (builds.classification's macro leaf).
--  The 'ust' precedent: close = the series LEVEL (a rate or an amount) and
--  open / high / low are NULL (an administered rate or an operation amount
--  has no intraday range); a row exists only where the source column is
--  not NULL, so the sparse series (LPR monthly, the MLF / outright-repo
--  tenders) carry their observation dates only — and the monthly statistics
--  carry their month-end dates only (cadence is the series' own: a window
--  of N rows is N days on a daily series, N months on a monthly one).
--  close keeps the source column's native NUMERIC type (no conversion — a
--  UNION with a double-precision column would retype the OTHER branches'
--  close too); each consumer casts at its own boundary. is_ohl_estimated is
--  always FALSE — the base-table alias contract of
--  analysis.mov_ave_spread.config.price_sources (consumers bind b.code /
--  b.close / b.is_ohl_estimated).
--
--  A VIEW, not a table: fully derived (the macro_series_identity precedent
--  — an identity TABLE would duplicate the PBoC tables and drift). The
--  market side (SHIBOR, repo fixings, the ChinaBond curves, CDS) is NOT
--  here: it is the `debt` domain.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stats.v_cn_macro_series AS
SELECT 'omo_rate' AS code, date,
       omo_rate AS close,
       NULL::double precision AS open,
       NULL::double precision AS high,
       NULL::double precision AS low,
       FALSE AS is_ohl_estimated
FROM stats.debt_omo WHERE omo_rate IS NOT NULL
UNION ALL
SELECT 'omo_rate_1d', date,
       omo_rate_1d,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_omo WHERE omo_rate_1d IS NOT NULL
UNION ALL
SELECT 'omo_quantity', date,
       omo_quantity,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_omo WHERE omo_quantity IS NOT NULL
UNION ALL
SELECT 'omo_quantity_1d', date,
       omo_quantity_1d,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_omo WHERE omo_quantity_1d IS NOT NULL
UNION ALL
SELECT 'mlf_rate', date,
       mlf_rate,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_mlf WHERE mlf_rate IS NOT NULL
UNION ALL
SELECT 'mlf_quantity', date,
       mlf_quantity,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_mlf WHERE mlf_quantity IS NOT NULL
UNION ALL
SELECT 'lpr_1y', date,
       lpr_1y,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_lpr WHERE lpr_1y IS NOT NULL
UNION ALL
SELECT 'lpr_5y', date,
       lpr_5y,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_lpr WHERE lpr_5y IS NOT NULL
UNION ALL
SELECT 'repo_net_injection', date,
       repo_net_injection,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_repo
UNION ALL
SELECT 'repo_cumulative', date,
       repo_cumulative,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_repo
UNION ALL
SELECT 'outright_repo_quantity', date,
       outright_repo_quantity,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.debt_outright_repo WHERE outright_repo_quantity IS NOT NULL
-- ---- PBoC monthly statistics (month-end grain, builds.pboc_stats) ----
-- 社会融资规模增量 (元): the total + its ten components
UNION ALL
SELECT 'afre_flow', date,
       afre_flow,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_flow IS NOT NULL
UNION ALL
SELECT 'afre_rmb_loans', date,
       afre_rmb_loans,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_rmb_loans IS NOT NULL
UNION ALL
SELECT 'afre_fx_loans', date,
       afre_fx_loans,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_fx_loans IS NOT NULL
UNION ALL
SELECT 'afre_entrusted_loans', date,
       afre_entrusted_loans,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_entrusted_loans IS NOT NULL
UNION ALL
SELECT 'afre_trust_loans', date,
       afre_trust_loans,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_trust_loans IS NOT NULL
UNION ALL
SELECT 'afre_undiscounted_ba', date,
       afre_undiscounted_ba,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_undiscounted_ba IS NOT NULL
UNION ALL
SELECT 'afre_corporate_bonds', date,
       afre_corporate_bonds,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_corporate_bonds IS NOT NULL
UNION ALL
SELECT 'afre_government_bonds', date,
       afre_government_bonds,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_government_bonds IS NOT NULL
UNION ALL
SELECT 'afre_equity_financing', date,
       afre_equity_financing,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_equity_financing IS NOT NULL
UNION ALL
SELECT 'afre_abs', date,
       afre_abs,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_abs IS NOT NULL
UNION ALL
SELECT 'afre_loans_written_off', date,
       afre_loans_written_off,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_flow WHERE afre_loans_written_off IS NOT NULL
-- 社会融资规模存量 (元) + its published YoY growth (%)
UNION ALL
SELECT 'afre_stock', date,
       afre_stock,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_stock WHERE afre_stock IS NOT NULL
UNION ALL
SELECT 'afre_stock_growth_pct', date,
       afre_stock_growth_pct,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_afre_stock WHERE afre_stock_growth_pct IS NOT NULL
-- 货币供应量 + 准货币 (元), the derived YoY growth (%), 国内信贷 and
-- its claims, 国外净资产
UNION ALL
SELECT 'm2', date,
       m2,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE m2 IS NOT NULL
UNION ALL
SELECT 'm1', date,
       m1,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE m1 IS NOT NULL
UNION ALL
SELECT 'm0', date,
       m0,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE m0 IS NOT NULL
UNION ALL
SELECT 'm2_yoy_pct', date,
       m2_yoy_pct,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE m2_yoy_pct IS NOT NULL
UNION ALL
SELECT 'm1_yoy_pct', date,
       m1_yoy_pct,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE m1_yoy_pct IS NOT NULL
UNION ALL
SELECT 'm0_yoy_pct', date,
       m0_yoy_pct,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE m0_yoy_pct IS NOT NULL
UNION ALL
SELECT 'quasi_money', date,
       quasi_money,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE quasi_money IS NOT NULL
UNION ALL
SELECT 'domestic_credit', date,
       domestic_credit,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE domestic_credit IS NOT NULL
UNION ALL
SELECT 'claims_on_government', date,
       claims_on_government,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE claims_on_government IS NOT NULL
UNION ALL
SELECT 'claims_on_nonfin_sectors', date,
       claims_on_nonfin_sectors,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE claims_on_nonfin_sectors IS NOT NULL
UNION ALL
SELECT 'claims_on_other_fin_sectors', date,
       claims_on_other_fin_sectors,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE claims_on_other_fin_sectors IS NOT NULL
UNION ALL
SELECT 'net_foreign_assets', date,
       net_foreign_assets,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_depository_corp_survey WHERE net_foreign_assets IS NOT NULL
-- 官方储备资产 — the USD-denominated series (亿美元) + the gold weight
-- (万盎司); the SDR-denominated twins stay outside the classification
UNION ALL
SELECT 'reserve_fx', date,
       reserve_fx,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_fx IS NOT NULL
UNION ALL
SELECT 'reserve_gold', date,
       reserve_gold,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_gold IS NOT NULL
UNION ALL
SELECT 'reserve_gold_10k_oz', date,
       reserve_gold_10k_oz,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_gold_10k_oz IS NOT NULL
UNION ALL
SELECT 'reserve_imf_position', date,
       reserve_imf_position,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_imf_position IS NOT NULL
UNION ALL
SELECT 'reserve_sdr_holdings', date,
       reserve_sdr_holdings,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_sdr_holdings IS NOT NULL
UNION ALL
SELECT 'reserve_other', date,
       reserve_other,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_other IS NOT NULL
UNION ALL
SELECT 'reserve_total', date,
       reserve_total,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_official_reserve WHERE reserve_total IS NOT NULL
-- 境外机构和个人持有境内人民币金融资产 (元) + the four-way total
UNION ALL
SELECT 'overseas_equities', date,
       overseas_equities,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_overseas_rmb_assets WHERE overseas_equities IS NOT NULL
UNION ALL
SELECT 'overseas_bonds', date,
       overseas_bonds,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_overseas_rmb_assets WHERE overseas_bonds IS NOT NULL
UNION ALL
SELECT 'overseas_loans', date,
       overseas_loans,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_overseas_rmb_assets WHERE overseas_loans IS NOT NULL
UNION ALL
SELECT 'overseas_deposits', date,
       overseas_deposits,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_overseas_rmb_assets WHERE overseas_deposits IS NOT NULL
UNION ALL
SELECT 'overseas_total', date,
       overseas_total,
       NULL::double precision, NULL::double precision, NULL::double precision,
       FALSE
FROM stats.pboc_overseas_rmb_assets WHERE overseas_total IS NOT NULL;

COMMENT ON VIEW stats.v_cn_macro_series IS
    'CN macro series (the CN 中国宏观 branch of stats.macro_classification — what the PBoC does and publishes: administered rates and open-market operations, plus its monthly statistics since 2026-12-05) reshaped to the (code, date) price-row contract: one branch per series off the date-grain PBoC tables — stats.debt_omo (omo_rate, omo_rate_1d, omo_quantity, omo_quantity_1d), stats.debt_mlf (mlf_rate, mlf_quantity), stats.debt_lpr (lpr_1y, lpr_5y), stats.debt_repo (repo_net_injection, repo_cumulative), stats.debt_outright_repo (outright_repo_quantity) — and off the month-end statistics tables: stats.pboc_afre_flow (afre_flow + ten components), stats.pboc_afre_stock (afre_stock, afre_stock_growth_pct), stats.pboc_depository_corp_survey (m0, m1, m2, the *_yoy_pct, quasi_money, domestic_credit, claims_*, net_foreign_assets), stats.pboc_official_reserve (the USD-denominated reserve_* series and reserve_gold_10k_oz), stats.pboc_overseas_rmb_assets (overseas_*). close = the series level (a rate in % or an amount in 元 for the CNY series (the source publishes 亿元 / 万亿元, scaled ×1e8 / ×1e12 at build — 2026-12-09 unit consolidation) or in 亿美元 / 万盎司 for the foreign-denominated reserve series; the ''ust'' precedent) in the source NUMERIC type, open/high/low NULL, a row only where the source column is not NULL. Derived — never INSERT directly. The single home of the CN series physical definition: read by stats.v_macro_series_identity, the mov_ave_spread source fetch + price source, the MA-spread chart source and the classification coverage.';
