-- ============================================================================
--  static.keyword_maps seed — OFFICIAL keyword gate (category_type=9).
--
--  The jev policy-IMPORTANCE read's init-filter vocabulary (2026-12-07,
--  user-directed "do keywords combination to do init filter, then by jev
--  to set up"; expanded 2026-12-08 after the live provider/keyword audit):
--  an article whose title/content matches ANY row of this family is
--  admitted to the importance jev read (llm_agents.news_digestions.jev_digest
--  — importance_score / importance_rank on text.news_digestions: 0 普通 /
--  1 部委级 / 2 中央级); articles below the gate are never read (NULL
--  importance_score forever, never queued by the backfill). Raw substring
--  probe (strpos), like the funding gate — never extracted, both target
--  columns NULL.
--
--  Vocabulary shape:
--    • top-tier meetings and bodies (中央经济工作会议 / 中央政治局 /
--      中共中央政治局 / 政治局会议 / 政治局常委会 / 中央财经委员会 /
--      中央金融工作会议 / 中央金融委 / 中央深改委 / 中央农村工作会议 /
--      国务院常务会议 / 国常会 / 金融委 / 国务院办公厅 / 国办 / 党中央 /
--      中共中央 / 全会 / 两会 / 全国人大 / 政府工作报告 / 十五五·十四五);
--    • top leadership (总理 / 总书记);
--    • economic ministries & regulators — both short AND full official
--      names (央行 / 中国人民银行 / 发改委 / 国家发展改革委 / 财政部 /
--      证监会 / 金融监管总局 / 国家金融监督管理总局 / 银保监会 / 工信部 /
--      商务部 / 住建部 / 国家统计局 / 统计局 / 医保局 / 能源局 /
--      市场监管总局 / 国资委 / 税务总局 / 海关总署 / 国家外汇管理局 /
--      外汇局 / 科技部 / 交通运输部 / 农业农村部 / 自然资源部 /
--      生态环境部 / 网信办);
--    • major policy & monetary levers (降准 / 降息 / LPR / 货币政策委员会 /
--      货币政策 / 财政政策 / 专项债 / 特别国债 / 超长期特别国债 / 化债 /
--      增量政策 / 稳增长 / 稳市 / 平准基金 / 以旧换新 / 新质生产力 /
--      扩大内需 / 提振消费 / 全国统一大市场 / 中长期资金).
--  Deliberately high-RECALL — ministry names hit routine data releases too,
--  and that is correct: they ARE ministry-level (rank 1) material; the jev
--  read sorts 中央级 out. THIS FILE owns the category_type=9 slice;
--  re-applies by DELETE of category_type=9 + INSERT — run the whole file
--  in ONE transaction. Mirrors: static.label_dim 'kw_category_type' 9 (+
--  _common/labels.py KW_CATEGORY_TYPE_CODE + the TS label-codes).
-- ============================================================================

BEGIN;
DELETE FROM static.keyword_maps
WHERE category_type = 9;

INSERT INTO static.keyword_maps (keyword, category_type) VALUES
    -- top-tier meetings and central bodies (rank-2 candidates)
    ('中央经济工作会议', 9), ('中央经济工作', 9),
    ('中共中央政治局', 9), ('中央政治局', 9), ('政治局会议', 9), ('政治局常委会', 9), ('政治局', 9),
    ('中央财经委员会', 9), ('中央财经委', 9), ('财经委', 9),
    ('中央金融工作会议', 9), ('中央金融委员会', 9), ('中央金融委', 9),
    ('中央深改委', 9), ('中央全面深化改革', 9), ('中央农村工作会议', 9),
    ('国务院常务会议', 9), ('国常会', 9),
    ('国务院金融委', 9), ('金融委', 9), ('国务院办公厅', 9), ('国办', 9), ('国务院', 9),
    ('党中央', 9), ('中共中央', 9),
    ('三中全会', 9), ('四中全会', 9), ('五中全会', 9), ('全会', 9),
    ('两会', 9), ('全国人大', 9), ('人大常委会', 9), ('政府工作报告', 9),
    ('十五五', 9), ('十四五', 9),
    -- top leadership (their economic statements are rank-2)
    ('总理', 9), ('总书记', 9),
    -- economic ministries & regulators (rank-1 candidates; short + full official names)
    ('央行', 9), ('中国人民银行', 9),
    ('发改委', 9), ('国家发改委', 9), ('国家发展改革委', 9),
    ('财政部', 9), ('证监会', 9),
    ('金融监管总局', 9), ('国家金融监督管理总局', 9), ('银保监会', 9),
    ('工信部', 9), ('商务部', 9), ('住建部', 9),
    ('国家统计局', 9), ('统计局', 9),
    ('医保局', 9), ('能源局', 9), ('市场监管总局', 9),
    ('国资委', 9), ('税务总局', 9), ('海关总署', 9),
    ('国家外汇管理局', 9), ('外汇局', 9),
    ('科技部', 9), ('交通运输部', 9), ('农业农村部', 9),
    ('自然资源部', 9), ('生态环境部', 9), ('网信办', 9),
    -- major policy & monetary levers
    ('降准', 9), ('降息', 9), ('LPR', 9),
    ('货币政策委员会', 9), ('货币政策', 9), ('财政政策', 9),
    ('专项债', 9), ('特别国债', 9), ('超长期特别国债', 9), ('化债', 9),
    ('增量政策', 9), ('稳增长', 9), ('稳市', 9), ('平准基金', 9),
    ('以旧换新', 9), ('新质生产力', 9),
    ('扩大内需', 9), ('提振消费', 9), ('全国统一大市场', 9), ('中长期资金', 9);
COMMIT;
