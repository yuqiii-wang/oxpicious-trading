-- News count by industry_id — the nav tree's chip counts (uncatalogued
-- ids surface as the Unclassified bucket; grouping includes the '' bucket
-- for untagged rows). The table is aliased n like the sibling list views:
-- the caller's default-exclusion clauses are correlated subqueries, which
-- need the outer row's alias to bind to — unqualified, each compares a
-- subquery row to itself and the count comes back empty for every chip.
-- Serves GET /api/news/themes and GET /api/news/strategy-themes.
-- args:
--   where_clause: fragment — "WHERE n.source = $n [AND n.author = $n]" / ""
--     (caller-built; may carry params)
SELECT COALESCE(n.industry_id, '') AS industry_id, COUNT(*)::text AS n
  FROM text.news n
  {{where_clause}}
 GROUP BY 1
