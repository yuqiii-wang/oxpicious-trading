-- rise_fall source fetch (index) — per-(code, date) raw close for a
-- caller-supplied code universe: index_identity x index_basic_stats.
-- Close-only: every rise/fall gauge derives from closes (close-based
-- ranges; the intraday variants live in mov_ave_high_low).
-- Feeds analysis.analysis_composites.rise_fall.
-- args:
--   codes: value text[] — the active code universe to fetch
            SELECT
                i.code,
                extract(epoch from i.date)::float8 AS date,
                b.close::float8 AS close
            FROM stats.index_identity i
            JOIN stats.index_basic_stats b ON b.date = i.date AND b.code = i.code
            WHERE i.code = ANY({{codes}}::text[])
              AND b.close IS NOT NULL
            ORDER BY i.code, i.date ASC
