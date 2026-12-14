-- ONE holder entity's positions over time: every security it holds, one
-- row per (security, report date) with the entity's registry header on
-- each row.
--
-- THE POSITION = the holder's rows on its PRIMARY list for that (security,
-- report date) — the lowest list_type it appears on: a stock's full
-- shareholder list (list_type 0) / an ETF's fund-holder list (2). The float
-- list (1) stands in only when it is the holder's only row there: the full
-- list is the TOTAL holding and its float twin the unrestricted PART of the
-- same position (5,172 twins on 2026-12-06, float <= full in all but 4), so
-- the two are never summed. A float-list position is either a holder the
-- stored full list does not rank, or a report stored with its float list
-- only (11 of 709 SZSE stock report dates on 2026-12-06 — the full list
-- prints in the report but nothing rescues it); full_list_present tells
-- which. Rows the holder prints more than once on ONE
-- list are separate positions and ARE summed (17 ETF rows the former
-- keep-one DISTINCT ON dropped: 中国人寿保险股份有限公司 in 588000 on
-- 2025-12-31 held 1.67B units at rank 1 + 491M at rank 10).
--
-- VALUE = the holding size x the security's last close ON OR BEFORE the
-- report date, within {{px_lookback_days}} calendar days — the RAW
-- (unadjusted) close, the price the holding actually had on that date.
-- Stocks read stats.stock_basic_stats, ETFs stats.etf_basic_stats, routed
-- on the position's own sec_type (it agrees with the classification type on
-- every row). No close in the window → price / value NULL, never a proxy:
-- the 2019-12-31 stock report (price history starts 2020-01-02) and every
-- ETF report before the code's price history starts (127 of 215 ETFs start
-- 2026-07-31) — 368 of 688 ETF (code, report date) pairs on 2026-12-06.
--
-- The security's name and type come from stats.sec_classification (ETF codes
-- are stored bare, stock codes suffixed — the join is on the stored form).
-- Serves GET /api/sec-holders/entity?holder_id=…[&sec_type=etf|stock]
-- args:
--   holder_id: value text — the registry entity's id (its normalized name)
--   position_sec_type: value int | null — label_dim 'sec_type' code; null = stocks + ETFs
--   sec_type_etf: value int — label_dim 'sec_type' code: etf (the ETF price table)
--   sec_type_stock: value int — label_dim 'sec_type' code: stock (the stock price table)
--   px_lookback_days: value int — calendar days back from the report date a close may lie
--   holder_type_decode: sqlFrag — labelDecodeSql('sec_owner_type', …)
--   holder_sub_type_decode: sqlFrag — labelDecodeSql('sec_owner_sub_type', …)
WITH held AS (
    -- the holder's printed rows, summed per (security, report date, list)
    SELECT p.code,
           p.report_date,
           p.list_type,
           min(p.sec_type)          AS sec_type,
           count(*)                 AS n_rows,
           sum(p.hold_shares)       AS hold_shares,
           sum(p.hold_ratio_pct)    AS hold_ratio_pct
      FROM stats.sec_holder_positions p
     WHERE p.holder_id = {{holder_id}}
       AND ({{position_sec_type}}::smallint IS NULL
            OR p.sec_type = {{position_sec_type}}::smallint)
     GROUP BY p.code, p.report_date, p.list_type
),
position AS (
    -- ONE row per (security, report date): the primary list's sum
    SELECT DISTINCT ON (code, report_date)
           code, report_date, sec_type, list_type, n_rows, hold_shares, hold_ratio_pct
      FROM held
     ORDER BY code, report_date, list_type
)
SELECT h.holder_id,
       h.name                              AS holder_name,
       h.type                              AS holder_type,
       {{holder_type_decode}}              AS holder_type_label,
       h.sub_type,
       {{holder_sub_type_decode}}          AS holder_sub_type_label,
       p.report_date::text                 AS report_date,
       p.code,
       c.name                              AS name,
       c.type                              AS sec_type,
       p.list_type,
       -- did the report's FULL list reach the table? A float-list position
       -- (list_type 1) means one of two things: the holder is not ranked on
       -- a full list that IS stored (its unrestricted shares, a plain fact),
       -- or the report was stored with its float list only (a data gap —
       -- the full list parses nowhere and nothing rescues it). FALSE here
       -- tells the second from the first.
       EXISTS (SELECT 1
                 FROM stats.sec_holder_positions f
                WHERE f.code = p.code
                  AND f.report_date = p.report_date
                  AND f.list_type = 0)       AS full_list_present,
       p.n_rows,
       p.hold_shares,
       p.hold_ratio_pct,
       px.px_date::text                    AS price_date,
       px.close                            AS price,
       round(p.hold_shares * px.close, 2)  AS hold_value_cny
  FROM position p
  JOIN stats.sec_holders h
    ON h.holder_id = {{holder_id}}
  LEFT JOIN (SELECT DISTINCT ON (code) code, name, type
               FROM stats.sec_classification
              WHERE type IN ('etf', 'stock') AND name <> ''
              ORDER BY code, parent_index_is_primary DESC) c
    ON c.code = p.code
  LEFT JOIN LATERAL (
        -- the last close on / before the report date, from the table the
        -- position's own type names (the other branch filters to nothing)
        (SELECT b.date AS px_date, b.close
           FROM stats.stock_basic_stats b
          WHERE p.sec_type = {{sec_type_stock}} AND b.code = p.code
            AND b.date <= p.report_date
            AND b.date >= p.report_date - {{px_lookback_days}}::int
          ORDER BY b.date DESC
          LIMIT 1)
        UNION ALL
        (SELECT b.date AS px_date, b.close
           FROM stats.etf_basic_stats b
          WHERE p.sec_type = {{sec_type_etf}} AND b.code = p.code
            AND b.date <= p.report_date
            AND b.date >= p.report_date - {{px_lookback_days}}::int
          ORDER BY b.date DESC
          LIMIT 1)
        ORDER BY px_date DESC
        LIMIT 1) px ON TRUE
 ORDER BY p.code, p.report_date
