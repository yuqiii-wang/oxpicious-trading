-- News Text States chart — ONE source class's daily news mood against
-- its index (text.news_text_daily, built by text.news_text_daily — the
-- digested articles about the market, LLM-read): per trading day the
-- index close (read live from stats.index_basic_stats), the day return,
-- the class's panel row (n_scored, level, trailing z, ewm halflife 3/10,
-- day change), the keyword tone z of the base row (a date-level
-- quantity — it lives on the scope-0 / all-classes row only), and the
-- TRAILING same-day correlation of level vs return: the mapping quality
-- the page plots, as a Pearson coefficient over the window's paired
-- observations assembled from window sums (corr() is not a window
-- function). Panel fields are NULL on days the class has no reading
-- (n_scored = 0) — the close still plots.
-- Serves GET /api/text/news-text-states/chart
-- args:
--   scope_kind: value int — the produced scope kind ('news_scope_kind' 0)
--   scope_code: value text — the scope's index code ('000001')
--   source_class: value int — the requested 'news_source_class' code
--   base_kind: value int — the scope kind of the base row (the same 0;
--              a separate slot so every value binds once)
--   base_class: value int — the base row's 'news_source_class' code (0)
WITH px AS (
    SELECT b.date, b.close
    FROM stats.index_basic_stats b
    WHERE b.code = {{scope_code}}::text
      AND b.close IS NOT NULL
),
s AS (
    SELECT p.date,
           p.close,
           lag(p.close) OVER (ORDER BY p.date)  AS prev_close,
           m.n_scored, m.sent_level, m.sent_z, m.sent_ema3, m.sent_ema10,
           m.sent_delta,
           t.kw_tone_z
    FROM px p
    LEFT JOIN text.news_text_daily m
      ON m.date = p.date
     AND m.scope_kind = {{scope_kind}}::smallint
     AND m.source_class = {{source_class}}::smallint
    LEFT JOIN text.news_text_daily t
      ON t.date = p.date
     AND t.scope_kind = {{base_kind}}::smallint
     AND t.source_class = {{base_class}}::smallint
),
x AS (
    SELECT *,
           -- NULLIF: a malformed zero close bar (see underlyings/
           -- securities.sql) reads as a NULL return, never a 500
           close / NULLIF(prev_close, 0) - 1 AS ret
    FROM s
),
w AS (
    SELECT date, close, ret, n_scored, sent_level, sent_z, sent_ema3,
           sent_ema10, sent_delta, kw_tone_z,
           count(ret * sent_level) OVER wnd AS roll_n,
           sum(ret)            OVER wnd AS sx,
           sum(sent_level)     OVER wnd AS sy,
           sum(ret * sent_level)           OVER wnd AS sxy,
           sum(ret * ret)                  OVER wnd AS sxx,
           sum(sent_level * sent_level)    OVER wnd AS syy
    FROM x
    WINDOW wnd AS (ORDER BY date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW)
)
SELECT date, close, ret, n_scored, sent_level, sent_z, sent_ema3,
       sent_ema10, sent_delta, kw_tone_z, roll_n,
       -- greatest(): a zero-variance window makes n*Σxx - (Σx)² land a
       -- hair below zero in floating point; clamped, it reads as the
       -- undefined correlation it is (NULL through the NULLIF).
       -- round(…, 4): the one derived column of this view — the panel
       -- columns arrive stored at 4 decimals, the coefficient is computed
       -- here and would otherwise reach the tooltip at full double width
       round((
         (roll_n * sxy - sx * sy)
           / NULLIF(sqrt(
               greatest(roll_n * sxx - sx * sx, 0)
               * greatest(roll_n * syy - sy * sy, 0)), 0)
       )::numeric, 4)
         AS roll_corr
FROM w
ORDER BY date
