-- ============================================================================
--  static.label_dim seed — SECURITY IDENTITY vocabularies
--
--  What a security / contract IS: the security class, listing board,
--  issuer classification, and the futures / options contract classes.
--  Owning tables: stats.stock_identity / sec_board_map (board),
--  stats.sec_issuers / stats.sec_holders / stats.sec_holder_positions
--  (sec_owner_type, holder_list_type), stats.stock_report_dividends
--  (stock_report_dividend_kind), stats.futures_identity +
--  analysis.futures_gap_quintiles (contract_type), stats.macro_identity
--  (macro_type, asset_class), stats.options_terms
--  + the analysis.options_* tables (option_type), the analysis.mov_ave*
--  family and analysis.pe_and_dividends (sec_type); skew_type is PENDING
--  (analysis.options_skewness_stats / live.options_intraday_skewness).
--  the ChinaBond curve axes of stats.debt_credit_curve (credit_curve,
--  bond_tenor — converted at birth 2026-11-28) and the rating axis of
--  static.debt_classification (credit_rating).
-- ============================================================================

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- sec_type: security class (converted in the analysis.mov_ave*
    -- family + analysis.pe_and_dividends + the analysis_signals tables
    -- — other sec_type columns keep TEXT, see 01_label_dim.sql header);
    -- debt (4) is NOT a security class: the ChinaBond yield-curve domain
    -- (static.debt_classification curve x bond_tenor series, code
    -- 'cgb_10y' shape) — the oracle tier's debt run scope
    -- (analysis.oracle_signals sec_type=4; no *_identity /
    -- *_basic_stats tables of its own). macro (5) is likewise a SCOPE,
    -- not a security class: the US + Global + CN macro series domain
    -- (stats.macro_classification.code: 'ust', 'SPX', 'GC', 'Au99.99',
    -- 'omo_rate', 'lpr_1y' … backed by us_treasury / us_index /
    -- macro_basic_stats and the PBoC tables) — the
    -- analysis.mov_ave* family's macro run scope (sec_type=5)
    ('sec_type',   0, 'etf',   0),
    ('sec_type',   1, 'index', 1),
    ('sec_type',   2, 'stock', 2),
    ('sec_type',   3, 'industry', 3),
    ('sec_type',   4, 'debt',   4),
    ('sec_type',   5, 'macro',  5),
    -- 6 exchange (2026-12-09, user-directed "add in classification a new
    -- scope exchange, that maps margins exchange"): the SIGNALS RISKS
    -- page's EXCHANGE scope — the two venues' official market-wide margin
    -- totals (analysis.exchange_margin_summary; codes 'SS' / 'SZ'). A
    -- SCOPE, not a security class (like debt / macro).
    ('sec_type',   6, 'exchange', 6),
    -- board: listing board
    ('board',      0, 'MAIN', 0),
    ('board',      1, 'STAR', 1),
    ('board',      2, 'GEM',  2),
    ('board',      3, 'BSE',  3),
    -- sec_owner_type: stats.sec_issuers.type + stats.sec_holders.type +
    -- stats.sec_holder_positions.holder_type vocabulary (CHECK order).
    -- 7-9 extend the original issuer registry vocabulary to the HOLDER
    -- domain (builds.financial_report holder lists): 7 fund = a fund
    -- product / asset-management plan as printed in a holder list
    -- (基金产品 / 资管计划), 8 state = central-state institutions
    -- (汇金 / 证金 / 财政部-style), 9 individual = natural persons.
    ('sec_owner_type', 0, 'fund_manager', 0),
    ('sec_owner_type', 1, 'broker',       1),
    ('sec_owner_type', 2, 'asset_manager', 2),
    ('sec_owner_type', 3, 'insurance',    3),
    ('sec_owner_type', 4, 'bank',         4),
    ('sec_owner_type', 5, 'company',      5),
    ('sec_owner_type', 6, 'other',        6),
    ('sec_owner_type', 7, 'fund',         7),
    ('sec_owner_type', 8, 'state',        8),
    ('sec_owner_type', 9, 'individual',   9),
    -- sec_owner_sub_type: stats.sec_holders.sub_type +
    -- stats.sec_holder_positions.sub_type — the STATE-OWNED refinement
    -- selected by the parent sec_owner_type (the external_resource_audit
    -- parent-selection pattern): state_<business> = the entity is
    -- state-owned at that business class (国有法人 nature or a
    -- central-state institution name); NULL = not state-owned.
    -- Code order mirrors the parent business types.
    ('sec_owner_sub_type', 0, 'state_fund',          0),
    ('sec_owner_sub_type', 1, 'state_insurance',     1),
    ('sec_owner_sub_type', 2, 'state_bank',          2),
    ('sec_owner_sub_type', 3, 'state_broker',        3),
    ('sec_owner_sub_type', 4, 'state_fund_manager',  4),
    ('sec_owner_sub_type', 5, 'state_asset_manager', 5),
    ('sec_owner_sub_type', 6, 'state_company',       6),
    -- holder_list_type: stats.sec_holder_positions.list_type — WHICH
    -- top-N holder list a position row comes from (a stock report can
    -- carry both shareholder lists; an ETF report carries fund_holder)
    ('holder_list_type', 0, 'shareholder_full',  0),
    ('holder_list_type', 1, 'shareholder_float', 1),
    ('holder_list_type', 2, 'fund_holder',       2),
    -- stock_report_dividend_kind: stats.stock_report_dividends.kind —
    -- WHICH dividend fact about a distribution year a report row states
    -- (builds.financial_report over the SZSE stock report markdown)
    ('stock_report_dividend_kind', 0, 'plan',           0),
    ('stock_report_dividend_kind', 1, 'implementation', 1),
    ('stock_report_dividend_kind', 2, 'annual_summary', 2),
    -- contract_type: futures
    ('contract_type', 0, 'index', 0),
    ('contract_type', 1, 'bond',  1),
    -- macro_type: macro daily family's instrument type (stats.macro_identity)
    -- — the type axis; its parent group rides the asset_class domain
    ('macro_type', 0, 'gold',      0),
    ('macro_type', 1, 'silver',    1),
    ('macro_type', 2, 'nat_gas',   2),
    ('macro_type', 3, 'crude_oil', 3),
    ('macro_type', 4, 'btc',       4),
    ('macro_type', 5, 'eth',       5),
    -- asset_class: macro daily family's asset class group
    -- (stats.macro_identity.asset_class) — parent of macro_type:
    -- precious_metal covers gold+silver, energy covers nat_gas+crude_oil,
    -- crypto covers btc+eth
    ('asset_class', 0, 'precious_metal', 0),
    ('asset_class', 1, 'energy',         1),
    ('asset_class', 2, 'crypto',         2),
    -- macro_source: stats.macro_classification.macro_source — which stats
    -- table backs each classified macro series (0 global macro daily bars,
    -- 1 US headline equity/dollar indices, 2 US Treasury yield curve,
    -- 3 US overnight rates SOFR + IORB, 4-8 the PBoC policy tables behind
    -- the CN macro series of stats.v_cn_macro_series: 4 OMO operations,
    -- 5 reverse-repo lifecycle stock, 6 outright-repo tenders, 7 MLF
    -- tenders, 8 LPR announcements; 9-13 the PBoC monthly STATISTICS tables
    -- behind the same view: 9 AFRE flow, 10 AFRE stock, 11 official reserve
    -- assets, 12 depository corporations survey, 13 overseas RMB assets)
    ('macro_source', 0, 'macro_daily', 0),
    ('macro_source', 1, 'us_index',    1),
    ('macro_source', 2, 'us_treasury', 2),
    ('macro_source', 3, 'us_short_rate', 3),
    ('macro_source', 4, 'debt_omo',    4),
    ('macro_source', 5, 'debt_repo',   5),
    ('macro_source', 6, 'debt_outright_repo', 6),
    ('macro_source', 7, 'debt_mlf',    7),
    ('macro_source', 8, 'debt_lpr',    8),
    ('macro_source', 9, 'pboc_afre_flow',             9),
    ('macro_source', 10, 'pboc_afre_stock',           10),
    ('macro_source', 11, 'pboc_official_reserve',     11),
    ('macro_source', 12, 'pboc_depository_corp_survey', 12),
    ('macro_source', 13, 'pboc_overseas_rmb_assets',  13),
    -- option_type: options contract class (converted 2026-10-07 —
    -- stats.options_terms + the analysis.options_* tables)
    ('option_type', 0, 'CALL', 0),
    ('option_type', 1, 'PUT',  1),
    -- PENDING domain: vocabulary registered ahead of the table
    -- conversion — the owning columns are STILL TEXT (see header)
    -- skew_type: options skew metric family (DDL order)
    ('skew_type',  0, 'oi_moneyness', 0),
    ('skew_type',  1, 'iv_smile',     1),
    ('skew_type',  2, 'greek_delta',  2),
    ('skew_type',  3, 'greek_gamma',  3),
    ('skew_type',  4, 'greek_vega',   4),
    -- credit_curve: stats.debt_credit_curve.credit_curve — WHICH ChinaBond
    -- credit-bond yield curve a row prices. Code order is semantic: family
    -- order (中短期票据 mtn → 城投债 lgbv → 二级资本债 t2 → 同业存单 ncd),
    -- rating high → low inside a family — three iconic grades per family.
    -- The label IS the downloads' curve_key and source-file prefix
    -- (chinabond_bzqx_<label>_YYYY).
    ('credit_curve',  0, 'mtn_aaa',      0),
    ('credit_curve',  1, 'mtn_aa_plus',  1),
    ('credit_curve',  2, 'mtn_aa',       2),
    ('credit_curve',  3, 'lgbv_aaa',     3),
    ('credit_curve',  4, 'lgbv_aa_plus', 4),
    ('credit_curve',  5, 'lgbv_aa_2',    5),
    ('credit_curve',  6, 't2_aaa_minus', 6),
    ('credit_curve',  7, 't2_aa_plus',   7),
    ('credit_curve',  8, 't2_aa',        8),
    ('credit_curve',  9, 'ncd_aaa',      9),
    ('credit_curve', 10, 'ncd_aa_plus', 10),
    ('credit_curve', 11, 'ncd_aa',      11),
    -- bond_tenor: stats.debt_credit_curve.tenor (and analysis.debt_* tenor
    -- columns) — the ChinaBond STANDARD-TENOR token (the source 标准期限说明
    -- column verbatim: Nd / Nm / Ny, codes 0..31 in ascending maturity so
    -- ORDER BY tenor IS the term structure), followed by the three composite
    -- MEAN tenors (codes 32..34, computed per curve per date in builds.bond):
    -- 32 'all' (mean of all published standard tenors 0..31), 33 'short'
    -- (mean of standard tenors <= 1y, codes 0..17), 34 'long' (mean of
    -- standard tenors > 1y, codes 18..31; absent for curves with no > 1y
    -- tenors such as NCDs).
    ('bond_tenor',  0, '0d',    0),
    ('bond_tenor',  1, '7d',    1),
    ('bond_tenor',  2, '14d',   2),
    ('bond_tenor',  3, '21d',   3),
    ('bond_tenor',  4, '1m',    4),
    ('bond_tenor',  5, '1.5m',  5),
    ('bond_tenor',  6, '2m',    6),
    ('bond_tenor',  7, '2.5m',  7),
    ('bond_tenor',  8, '3m',    8),
    ('bond_tenor',  9, '4m',    9),
    ('bond_tenor', 10, '5m',   10),
    ('bond_tenor', 11, '6m',   11),
    ('bond_tenor', 12, '7m',   12),
    ('bond_tenor', 13, '8m',   13),
    ('bond_tenor', 14, '9m',   14),
    ('bond_tenor', 15, '10m',  15),
    ('bond_tenor', 16, '11m',  16),
    ('bond_tenor', 17, '1y',   17),
    ('bond_tenor', 18, '2y',   18),
    ('bond_tenor', 19, '3y',   19),
    ('bond_tenor', 20, '4y',   20),
    ('bond_tenor', 21, '5y',   21),
    ('bond_tenor', 22, '6y',   22),
    ('bond_tenor', 23, '7y',   23),
    ('bond_tenor', 24, '8y',   24),
    ('bond_tenor', 25, '9y',   25),
    ('bond_tenor', 26, '10y',  26),
    ('bond_tenor', 27, '15y',  27),
    ('bond_tenor', 28, '20y',  28),
    ('bond_tenor', 29, '30y',  29),
    ('bond_tenor', 30, '40y',  30),
    ('bond_tenor', 31, '50y',  31),
    ('bond_tenor', 32, 'all',  32),
    ('bond_tenor', 33, 'short', 33),
    ('bond_tenor', 34, 'long', 34),
    -- credit_rating: static.debt_classification.credit_rating — the
    -- rating a ChinaBond CREDIT curve is graded at. Code order is the
    -- rating ladder high → low. AA(2) is ChinaBond's second layer inside
    -- the AA grade (its weaker half); the un-rated treasury curve has
    -- no code (NULL).
    ('credit_rating', 0, 'aaa',       0),
    ('credit_rating', 1, 'aaa_minus', 1),
    ('credit_rating', 2, 'aa_plus',   2),
    ('credit_rating', 3, 'aa',        3),
    ('credit_rating', 4, 'aa_2',      4),
    -- cds_index: stats.debt_cds.cds_index — WHICH ChinaMoney CDS index
    -- (CFETS-SHCH CDS指数) a row quotes. Code order is the site's index
    -- tab order (the CDSIndexList record order): the flagship high-grade
    -- index first, then the private-enterprise index, then the three
    -- thematic CBR indexes.
    ('cds_index', 0, 'high_grade',     0),
    ('cds_index', 1, 'private_ent',    1),
    ('cds_index', 2, 'yrd',            2),
    ('cds_index', 3, 'sci_tech',       3),
    ('cds_index', 4, 'carbon_neutral', 4);
