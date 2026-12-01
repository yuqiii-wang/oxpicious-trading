-- ============================================================================
--  static.debt_classification seed — the 13 ChinaBond yield curves
--  (per-scope DELETE + INSERT: re-appliable; the source of record —
--  table DDL in debt_classification.sql beside this file).
--
--  Mirrors downloads.bond.chinabond's universe: the treasury curve
--  (chinabond_bzqx_treasury_bond_YYYY) + the 12 credit curves
--  (chinabond_bzqx_<credit_curve>_YYYY, the static.label_dim
--  'credit_curve' codes 0..11).
--
--    RATES 利率债   CGB 国债            cgb
--    CREDIT 信用债  MTN 中短期票据       mtn_aaa, mtn_aa_plus, mtn_aa
--                   LGFV 城投债          lgbv_aaa, lgbv_aa_plus, lgbv_aa_2
--                   T2 二级资本债        t2_aaa_minus, t2_aa_plus, t2_aa
--                   NCD 同业存单         ncd_aaa, ncd_aa_plus, ncd_aa
--
--  Names are ChinaBond's own curve names; credit_curve is the label code
--  the curve's stats.debt_credit_curve rows carry (NULL = the treasury
--  curve, the wide stats.debt_treasury table); credit_rating the
--  'credit_rating' label code.
-- ============================================================================
DELETE FROM static.debt_classification;

INSERT INTO static.debt_classification
    (code, name, sector_id, sector_label, industry_id, industry_label,
     industry_slug, is_industry_not_strategy, credit_curve, credit_rating)
VALUES
    -- RATES 利率债 — the risk-free curve every credit spread is measured
    -- against (stats.debt_treasury)
    ('cgb',         '中债国债收益率曲线',                     'RATES',  '利率债', 'CGB',  '国债',       'cgb',  TRUE, NULL, NULL),
    -- CREDIT 信用债 — 中短期票据 MTN: the generic credit benchmark
    ('mtn_aaa',     '中债中短期票据收益率曲线(AAA)',            'CREDIT', '信用债', 'MTN',  '中短期票据', 'mtn',  TRUE, 0,    0),
    ('mtn_aa_plus', '中债中短期票据收益率曲线(AA+)',            'CREDIT', '信用债', 'MTN',  '中短期票据', 'mtn',  TRUE, 1,    2),
    ('mtn_aa',      '中债中短期票据收益率曲线(AA)',             'CREDIT', '信用债', 'MTN',  '中短期票据', 'mtn',  TRUE, 2,    3),
    -- 城投债 LGFV: local-government financing vehicles
    ('lgbv_aaa',    '中债城投债收益率曲线(AAA)',               'CREDIT', '信用债', 'LGFV', '城投债',     'lgbv', TRUE, 3,    0),
    ('lgbv_aa_plus','中债城投债收益率曲线(AA+)',               'CREDIT', '信用债', 'LGFV', '城投债',     'lgbv', TRUE, 4,    2),
    ('lgbv_aa_2',   '中债城投债收益率曲线(AA(2))',             'CREDIT', '信用债', 'LGFV', '城投债',     'lgbv', TRUE, 5,    4),
    -- 二级资本债 T2: commercial banks' tier-2 capital bonds
    ('t2_aaa_minus','中债商业银行二级资本债收益率曲线(AAA-)',   'CREDIT', '信用债', 'T2',   '二级资本债', 't2',   TRUE, 6,    1),
    ('t2_aa_plus',  '中债商业银行二级资本债收益率曲线(AA+)',    'CREDIT', '信用债', 'T2',   '二级资本债', 't2',   TRUE, 7,    2),
    ('t2_aa',       '中债商业银行二级资本债收益率曲线(AA)',     'CREDIT', '信用债', 'T2',   '二级资本债', 't2',   TRUE, 8,    3),
    -- 同业存单 NCD: negotiable certificates of deposit
    ('ncd_aaa',     '中债商业银行同业存单收益率曲线(AAA)',       'CREDIT', '信用债', 'NCD',  '同业存单',   'ncd',  TRUE, 9,    0),
    ('ncd_aa_plus', '中债商业银行同业存单收益率曲线(AA+)',       'CREDIT', '信用债', 'NCD',  '同业存单',   'ncd',  TRUE, 10,   2),
    ('ncd_aa',      '中债商业银行同业存单收益率曲线(AA)',        'CREDIT', '信用债', 'NCD',  '同业存单',   'ncd',  TRUE, 11,   3);
