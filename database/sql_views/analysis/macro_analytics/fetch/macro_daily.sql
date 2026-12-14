-- Macro analytics pipeline (analysis.macro_analytics) — the global
-- commodity / crypto session closes and the SGE spot closes
-- (stats.macro_basic_stats). The COMEX / crypto rows carry their US /
-- UTC trade date (the overnight window rule); the SGE Au99.99 / Ag99.99
-- rows are CN-calendar (same-date).
-- args:
--   codes — text[] — the stats.macro_basic_stats series codes to read
    SELECT m.code,
           extract(epoch from m.date)::float8 AS date_epoch,
           m.close::float8 AS close
    FROM stats.macro_basic_stats m
    WHERE m.code = ANY({{codes}}::text[])
      AND m.close IS NOT NULL
    ORDER BY m.date
