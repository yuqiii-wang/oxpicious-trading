-- ============================================================================
--  static.keyword_maps seed — FUNDING keyword gate (category_type=8).
--
--  The jev FUNDING-inflow read's init-filter vocabulary (2026-12-07,
--  user-directed "do keywords combination to do init filter, then by jev
--  to set up"): an article whose title/content matches ANY row of this
--  family is admitted to the funding-inflow jev read
--  (llm_agents.news_digestions.jev_digest — p_funding / is_funding on
--  text.news_digestions); articles below the gate are never read (NULL
--  p_funding forever, never queued by the backfill). The match is a raw
--  substring probe (strpos) in the queue view + the pipeline fetch — NOT
--  the extraction pass: these rows are never extracted as keywords and
--  never tag an industry (both target columns NULL; the extraction is an
--  allowlist on category_type 0..2), so no text.news_keywords backfill is
--  needed for a corpus-wide catch-up.
--
--  Vocabulary shape: WHO the new money is (state-backed and
--  government-guidance funds: 国家大基金 / 国调基金 / 险资 / 社保基金 /
--  汇金; industry funds being set up), WHAT the flow does (增持 / 注资 /
--  增资 / 募资 / 入市 / 举牌 / 战略投资 / 定增) and the explicit flow
--  nouns (增量资金 / 北向资金 / 外资流入). Deliberately high-RECALL —
--  the jev read is the precision step — but bare 回购 is excluded: the
--  substring hits 逆回购 (the PBoC OMO operation) in every daily money-
--  market item, which is not a capital-inflow story. THIS FILE owns
--  exactly the keywords listed below; re-applies by DELETE of its own
--  keywords within the slice + INSERT — run the whole file in ONE
--  transaction. Mirrors: static.label_dim 'kw_category_type' 8 (+
--  _common/labels.py KW_CATEGORY_TYPE_CODE + the TS label-codes).
-- ============================================================================

BEGIN;
DELETE FROM static.keyword_maps
WHERE category_type = 8
  AND keyword = ANY (ARRAY[
    '国家大基金', '大基金', '集成电路产业投资基金',
    '国调基金', '国投基金', '国新基金', '国新投资', '汇金',
    '险资', '社保基金', '养老金产品',
    '政府引导基金', '产业基金', '产业投资基金', '创投基金', '母基金',
    '设立基金', '成立基金',
    '增持', '增持回购', '回购增持', '举牌',
    '注资', '增资', '募资',
    '入市', '增量资金', '北向资金', '外资流入',
    '战略投资', '战略入股', '定增'
  ]);
INSERT INTO static.keyword_maps (keyword, category_type) VALUES
    -- state-backed / government-guidance capital: the fund WHO
    ('国家大基金', 8), ('大基金', 8), ('集成电路产业投资基金', 8),
    ('国调基金', 8), ('国投基金', 8), ('国新基金', 8), ('国新投资', 8),
    ('汇金', 8),
    ('险资', 8), ('社保基金', 8), ('养老金产品', 8),
    -- industry funds being launched (new money entering an industry)
    ('政府引导基金', 8), ('产业基金', 8), ('产业投资基金', 8),
    ('创投基金', 8), ('母基金', 8),
    ('设立基金', 8), ('成立基金', 8),
    -- the flow ACTIONS (verb/noun_verb class; is_negation stays false —
    -- a negated mention still names the topic, and the gate is a
    -- high-recall probe, not the verdict)
    ('增持', 8), ('增持回购', 8), ('回购增持', 8), ('举牌', 8),
    ('注资', 8), ('增资', 8), ('募资', 8),
    ('入市', 8),
    -- the explicit flow NOUNS
    ('增量资金', 8), ('北向资金', 8), ('外资流入', 8),
    -- company-level capital events that put new money to work
    ('战略投资', 8), ('战略入股', 8), ('定增', 8);
COMMIT;
