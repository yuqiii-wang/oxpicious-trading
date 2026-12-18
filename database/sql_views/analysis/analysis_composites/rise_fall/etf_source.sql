-- rise_fall source fetch (ETF) — per-(code, date) ADJUSTED close for a
-- caller-supplied code universe: etf_identity x etf_basic_stats x LEFT
-- JOIN etf_adjustment (adj_close fallback to raw — the ma-spread source
-- convention: dividend weeks do not read as falls). Close-only.
-- Feeds analysis.analysis_composites.rise_fall.
-- args:
--   codes: value text[] — the active code universe to fetch
            SELECT
                i.code,
                extract(epoch from i.date)::float8 AS date,
                COALESCE(a.adj_close, b.close)::float8 AS close
            FROM stats.etf_identity i
            JOIN stats.etf_basic_stats b ON b.date = i.date AND b.code = i.code
            LEFT JOIN stats.etf_adjustment a ON a.date = i.date AND a.code = i.code
            WHERE i.code = ANY({{codes}}::text[])
              AND b.close IS NOT NULL
            ORDER BY i.code, i.date ASC
