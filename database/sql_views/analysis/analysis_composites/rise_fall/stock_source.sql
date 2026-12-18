-- rise_fall source fetch (stock) — per-(code, date) raw close for a
-- caller-supplied code universe: stock_identity x stock_basic_stats
-- (raw close — the ma-spread source convention). Close-only.
-- Feeds analysis.analysis_composites.rise_fall.
-- args:
--   codes: value text[] — the active code universe to fetch
            SELECT
                i.code,
                extract(epoch from i.date)::float8 AS date,
                b.close::float8 AS close
            FROM stats.stock_identity i
            JOIN stats.stock_basic_stats b ON b.date = i.date AND b.code = i.code
            WHERE i.code = ANY({{codes}}::text[])
              AND b.close IS NOT NULL
            ORDER BY i.code, i.date ASC
