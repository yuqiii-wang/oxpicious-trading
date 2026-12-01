-- Market regimes — the STORED shading spans from each code's anchor date
-- on (stats.market_regime_spans; a span qualifies when it ENDS on or after
-- the anchor, so the span straddling the anchor is included). The
-- incremental build re-derives the spans from its spans anchor and needs
-- the tail it replaces plus the straddling span's start (the re-derived
-- first run continues it when the regime is unchanged).
-- args:
--   sec_type: value smallint — the scoped static.label_dim sec_type code
--   codes: value text[] — the codes to read (sorted)
--   anchors: value date[] — per-code earliest end date to read, parallel to codes
    SELECT s.code,
           s.regime,
           extract(epoch from s.start_date)::float8 AS start_date,
           extract(epoch from s.end_date)::float8 AS end_date,
           s.span_days
    FROM unnest({{codes}}::text[], {{anchors}}::date[]) AS a(code, anchor)
    JOIN stats.market_regime_spans s
      ON s.code = a.code
     AND s.sec_type = {{sec_type}}::smallint
     AND s.end_date >= a.anchor
    ORDER BY s.code, s.start_date ASC
