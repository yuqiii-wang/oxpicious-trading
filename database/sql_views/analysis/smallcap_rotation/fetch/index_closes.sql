-- Small-cap rotation — the daily closes for the composite's members and
-- the broad benchmark (the chart-side source the crowdedness stack
-- reads). Dates come out as epoch seconds (the DB-read convention —
-- the caller converts with epoch_col_to_dt64).
-- args:
--   codes: value text[] — the member codes + the benchmark code
    SELECT b.code,
           EXTRACT(EPOCH FROM b.date)::float8 AS date_epoch,
           b.close::float8 AS close
    FROM stats.index_basic_stats b
    WHERE b.code = ANY({{codes}}::text[])
      AND b.close IS NOT NULL
    ORDER BY b.date
