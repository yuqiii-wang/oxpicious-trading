-- Curated important stock codes (importance_rank <= 1 in
-- stats.sec_importance_ranks, sec_type = 2 'stock'): mega-heavyweights
-- (rank 0) + heavyweights and 000300/000688 constituents (rank 1).
-- Serves GET /api/strategy/important-stocks and server-side run guards.
    SELECT code
    FROM stats.sec_importance_ranks
    WHERE sec_type = 2
      AND importance_rank <= 1
    ORDER BY importance_rank ASC, code ASC
