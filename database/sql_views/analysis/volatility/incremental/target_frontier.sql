-- Volatility pipeline (analysis.volatility) — each scoped code's newest
-- stored row date and row count: the TARGET side of the per-code
-- incremental plan (a code absent here has never been built — its whole
-- history is in the scope; a code with FEWER rows than its bars carries
-- an interior hole and is rewritten whole). Read on the table's primary
-- key columns (sec_type, code, date).
-- Executed by analysis/volatility/incremental.py (IncrementalPlanner.plan).
-- args: sec_type: value smallint — SEC_TYPE_CODE[sec_type]
--       codes: value text[] — the run's code scope
    SELECT v.code, MAX(v.date) AS last_date, COUNT(*) AS n_rows
    FROM analysis.volatility v
    WHERE v.sec_type = {{sec_type}}
      AND v.code = ANY({{codes}}::text[])
    GROUP BY v.code
    ORDER BY v.code
