-- ============================================================================
--  static.label_dim seed — SECURITY IDENTITY vocabularies
--
--  What a security / contract IS: the security class, listing board,
--  owner classification, and the futures / options contract classes.
--  Owning tables: stats.stock_identity / sec_board_map (board),
--  stats.sec_owners (sec_owner_type), stats.futures_identity +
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
    -- *_basic_stats tables of its own)
    ('sec_type',   0, 'etf',   0),
    ('sec_type',   1, 'index', 1),
    ('sec_type',   2, 'stock', 2),
    ('sec_type',   3, 'industry', 3),
    ('sec_type',   4, 'debt',   4),
    -- board: listing board
    ('board',      0, 'MAIN', 0),
    ('board',      1, 'STAR', 1),
    ('board',      2, 'GEM',  2),
    ('board',      3, 'BSE',  3),
    -- sec_owner_type: stats.sec_owners.type vocabulary (CHECK order)
    ('sec_owner_type', 0, 'fund_manager', 0),
    ('sec_owner_type', 1, 'broker',       1),
    ('sec_owner_type', 2, 'asset_manager', 2),
    ('sec_owner_type', 3, 'insurance',    3),
    ('sec_owner_type', 4, 'bank',         4),
    ('sec_owner_type', 5, 'company',      5),
    ('sec_owner_type', 6, 'other',        6),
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
    -- bond_tenor: stats.debt_credit_curve.tenor — the ChinaBond
    -- STANDARD-TENOR token (the source 标准期限说明 column verbatim: Nd /
    -- Nm / Ny). Code order is semantic: ascending maturity, so ORDER BY
    -- tenor IS the term structure. The union over the credit_curve
    -- curves' published tenor sets (each curve carries a subset).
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
    -- credit_rating: static.debt_classification.credit_rating — the
    -- rating a ChinaBond CREDIT curve is graded at. Code order is the
    -- rating ladder high → low. AA(2) is ChinaBond's second layer inside
    -- the AA grade (its weaker half); the un-rated treasury curve has
    -- no code (NULL).
    ('credit_rating', 0, 'aaa',       0),
    ('credit_rating', 1, 'aaa_minus', 1),
    ('credit_rating', 2, 'aa_plus',   2),
    ('credit_rating', 3, 'aa',        3),
    ('credit_rating', 4, 'aa_2',      4);
