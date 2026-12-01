-- Market regimes — the registry's per-code footprint for ONE sec_type: the
-- incremental build's scope-detection read. Per code: the last stored date
-- (hi) and the stored row count — enough to split the active universe into
-- window-fetched codes (a stored history long enough to warm-start from),
-- full-fetched codes (no / short stored history) and stale codes (stored
-- but no longer in the active universe).
-- args:
--   sec_type: value smallint — the scoped static.label_dim sec_type code
    SELECT code,
           extract(epoch from MAX(date))::float8 AS hi,
           COUNT(*)::int AS n_rows
    FROM stats.market_regimes
    WHERE sec_type = {{sec_type}}::smallint
    GROUP BY code
    ORDER BY code ASC
