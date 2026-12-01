-- pe-stage weekly gate — INDEX leg (analysis.pe_and_dividends).
--
-- index/industry PE is weekly-sourced: the CSIndex peg series (the only
-- pe source an index has) merges into stats.index_valuation once a week
-- via downloads.index.csindex.pe + the nightly builds.index ingest.
-- Between merges the nightly pe pass finds missing dates whose source pe
-- is still NULL and would fetch + compute the full index history to
-- write nothing — the gate asks whether ANY source pe exists beyond
-- analysis.pe's own frontier; false = skip the stage this run (the
-- downloads_weekly self-gate pattern, data-driven: this service still
-- exits nightly for the daily-sourced stages). COALESCE down to a
-- pre-history floor so an empty analysis.pe (first run) is always due.
-- args: none
SELECT EXISTS (
    SELECT 1
    FROM stats.index_valuation iv
    WHERE iv.pe IS NOT NULL
      AND iv.date > COALESCE(
          (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 1),
          '1900-01-01'::date)
) AS due
