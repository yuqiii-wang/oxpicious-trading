-- Source-data audit rows — per-member coverage from
-- monitor.src_data_audit, each member's last_date re-derived at query time
-- from the source tables (the served types' live CTEs ride caller
-- fragments — their per-type src_type guards $4.. are variable-arity, so
-- the params stay caller-assembled; $1..$3 are the fixed filter/limit
-- params the route binds itself). Codes with no live rows fall back to
-- the stored audit value; q narrows by code substring or display name.
-- The display name is the row's own (the news / ai_daily rows carry
-- name) or, for the security rows, stats.sec_classification's — joined on
-- the ROW's own type label (decoded through static.label_dim), so an
-- index and an ETF sharing a bare 6-digit code never cross-match and the
-- name resolves under every filter, "all" included.
-- Serves GET /api/monitor/src-data-audit (the rows block; counts are
-- src_audit_counts).
-- args:
--   src_type_decode: fragment — labelDecodeSql("src_type", "a.src_type")
--   live_ctes: fragment — the served types' last_date CTE definitions
--     joined ", " (e.g. "li AS (...), le AS (...)")
--   last_date_expr: fragment — "COALESCE(li.last_date, ...,
--     a.last_date::text)" over the served CTE names
--   live_joins: fragment — the served types' LEFT JOINs, each guarded by
--     its own $n src_type param (bare 6-digit codes exist in BOTH the
--     index and ETF identity tables — an unguarded join could cross-match)
WITH {{live_ctes}}
SELECT a.src_type, a.code, a.exchange, a.board, a.n_days,
       a.first_date::text AS first_date,
       {{last_date_expr}} AS last_date,
       a.updated_at,
       COALESCE(a.name, sc.name) AS name
FROM monitor.src_data_audit a
LEFT JOIN LATERAL (
     SELECT s.name
       FROM stats.sec_classification s
      WHERE s.code = a.code AND s.type = {{src_type_decode}}
      ORDER BY s.parent_index_is_primary DESC
      LIMIT 1
) sc ON TRUE
{{live_joins}}
WHERE ($1::smallint IS NULL OR a.src_type = $1)
  AND ($2::text = '' OR a.code ILIKE '%' || $2 || '%'
                  OR a.name ILIKE '%' || $2 || '%'
                  OR sc.name ILIKE '%' || $2 || '%')
ORDER BY a.src_type, a.code
LIMIT $3
