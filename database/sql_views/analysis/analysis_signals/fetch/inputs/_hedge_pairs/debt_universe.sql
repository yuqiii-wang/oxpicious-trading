-- The hedge_pairs family's DEBT-mode universe (2026-11-29, user-directed
-- "in Hedge Pairs signals, set up a new mode debt, in which yield curve
-- and index curve and broadmarket curve three curves are present", then
-- "only study about broad market index such as 沪深300"): the EQUITY leg
-- candidates — the repo's broad-market FLAGSHIPS
-- (stats.sec_index_tags.industry_id = 'benchmark_broadmarket': 上证指数
-- 000001 / 上证50 000016 / 沪深300 000300 / 科创50 000688 / 深证成指
-- 399001 / 创业板指 399006) that carry an EARNINGS YIELD source
-- (analysis.pe rows, sec_type
-- index, pe > 0 — the equity-bond premium's equity leg) and daily closes.
-- A flagship without PE (399001 — SZSE-published, csindex serves no PE
-- for it) drops out here and rejoins automatically once a PE source
-- lands. Every equity leg pairs with EACH yield leg of config
-- HP_DEBT_YIELD_LEGS (the pair code '<index>~<curve>_<tenor>').
-- args:
--   index_stats_table: fragment — stats.index_basic_stats
--   sec_type_index: value smallint — the 'sec_type' label code for index
        SELECT DISTINCT t.code AS leg_a
        FROM stats.sec_index_tags t
        JOIN analysis.pe p
          ON p.code = t.code
         AND p.sec_type = {{sec_type_index}}
         AND p.pe > 0
        JOIN {{index_stats_table}} b
          ON b.code = t.code
         AND b.close IS NOT NULL
        WHERE t.industry_id = 'benchmark_broadmarket'
        ORDER BY t.code
