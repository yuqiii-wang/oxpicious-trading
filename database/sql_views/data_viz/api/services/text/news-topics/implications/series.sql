-- Trending Topics — ONE topic's underlying CLOSE curve(s): what the
-- implications read rebases, and what the response also serves as the
-- underlying's own close TREND (`trend` — the service trims it to the
-- topic's first measured day; a multi-curve fallback is averaged there
-- onto one level, 100 on that first day).
-- A path value is the curve's own close on the offset day over its close
-- on the TRENDING DAY — the curve read off its levels, never a chain of
-- daily changes (a chain bridges a missing bar and drifts with the
-- compounding).
--
-- SPAN — the curve keeps its OWN trading days, never the panel's: from
-- one calendar year before the topic's first measured day (the
-- 60-trading-day lookback of the earliest anchors, with a wide margin)
-- to the underlying's LATEST close, so a forward window runs past the
-- panel's last day (a trending day this morning reads tonight's bar).
-- `measured` marks the axis days the topic holds a presence row for —
-- the days the ALL-DAYS baseline anchors on (its comparison population
-- stays era-matched: the panel's span, not the underlying's whole
-- history), while each anchor's path reads the whole curve.
--
-- The curves follow the underlying's basis — UNION ALL arms (no CASE),
-- the shared block's own resolution:
--   an industry WITH a composite      the composite's mean close
--                                     (comp_px — the block scopes it to
--                                     the aimed industry): one curve;
--   a market-state / theme topic      the SSE Composite (mkt): one curve;
--   an industry WITHOUT a composite   each mapped security's own close
--                                     (the block's `need` set — an index
--                                     its published close, an ETF its
--                                     SPLIT-ADJUSTED close,
--                                     stats.etf_adjustment.adj_close
--                                     with the raw close the fallback:
--                                     the mov_ave_spread source's price;
--                                     the raw ETF close would print a
--                                     cliff at every split): the service
--                                     rebases every curve to 100 at the
--                                     trending day and averages them.
-- `basis` rides every row (the response header's underlying basis). An
-- industry with neither a composite nor a mapped security returns no row.
-- Serves GET /api/text/news-topics/implications
-- args:
--   ctes:              fragment — the shared underlying block,
--                      topic-scoped (newsTopicCtes({ topicScope: true }))
--   topic_kind:        value smallint — the 'news_topic_kind' code
--   topic_key:         value text — the topic's flattened identity
--   kind_industry:     value smallint — the industry 'news_topic_kind'
--                      code
--   kind_market:       value smallint — the market-state code
--   kind_theme:        value smallint — the theme code
--   market_code:       value text — the SSE Composite's code
WITH aim AS (
    SELECT {{topic_kind}}::smallint AS topic_kind,
           {{topic_key}}::text      AS topic_key
),
{{ctes}},
-- the topic's first measured day — where the curve's span opens
first_day AS (
    SELECT min(p.date) AS at
    FROM text.news_topic_presence p
    WHERE p.topic_kind = {{topic_kind}}::smallint
      AND COALESCE(p.industry_id, p.category_code::TEXT) = {{topic_key}}::text
),
curves AS (
    SELECT industry_id::text AS curve_key, date, close,
           'composite'::text AS basis
    FROM comp_px
    WHERE (SELECT topic_kind FROM aim) = {{kind_industry}}::smallint
      AND date >= (SELECT at FROM first_day) - 365
    UNION ALL
    SELECT {{market_code}}::text AS curve_key, date, close,
           'market'::text AS basis
    FROM mkt
    WHERE (SELECT topic_kind FROM aim)
            IN ({{kind_market}}::smallint, {{kind_theme}}::smallint)
      AND date >= (SELECT at FROM first_day) - 365
    UNION ALL
    SELECT n.code AS curve_key, i.date, i.close::float8 AS close,
           'mapped_index'::text AS basis
    FROM need n
    JOIN (SELECT b.code, b.date, b.close::float8 AS close
          FROM stats.index_basic_stats b
          WHERE b.close IS NOT NULL
            AND b.date >= (SELECT at FROM first_day) - 365) i ON i.code = n.code
    WHERE (SELECT topic_kind FROM aim) = {{kind_industry}}::smallint
      AND n.type = 'index'
    UNION ALL
    SELECT n.code AS curve_key, a.date, a.adj_close::float8 AS close,
           'mapped_etf'::text AS basis
    FROM need n
    JOIN (SELECT b.code, b.date,
                 COALESCE(adj.adj_close, b.close)::float8 AS adj_close
          FROM stats.etf_basic_stats b
          LEFT JOIN stats.etf_adjustment adj
                 ON adj.code = b.code AND adj.date = b.date
          WHERE b.close IS NOT NULL
            AND b.date >= (SELECT at FROM first_day) - 365) a ON a.code = n.code
    WHERE (SELECT topic_kind FROM aim) = {{kind_industry}}::smallint
      AND n.type = 'etf'
)
SELECT c.curve_key, c.date, c.close, c.basis,
       p.date IS NOT NULL AS measured
FROM curves c
LEFT JOIN text.news_topic_presence p
       ON p.topic_kind = {{topic_kind}}::smallint
      AND COALESCE(p.industry_id, p.category_code::TEXT) = {{topic_key}}::text
      AND p.date = c.date
ORDER BY c.curve_key, c.date
