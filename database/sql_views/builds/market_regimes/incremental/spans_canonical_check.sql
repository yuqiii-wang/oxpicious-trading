-- Market regimes — the shading table's CANONICAL CHECK for one sec_type:
-- stats.market_regime_spans must equal a fresh gaps-and-islands collapse
-- of stats.market_regimes (one row per maximal run of consecutive
-- same-regime rows; end_date and span_days as the registry dictates).
-- The incremental build runs this after writing: the states are protected
-- by their primary key, the spans are not — a wrong merge there is
-- silent without this check (the 2026-11-26 first live run double-counted
-- span_days on 180 continued spans; only this query saw it).
--
-- Returns three counts, all of which must be 0:
--   only_stored  — span rows with no counterpart in the registry's runs
--   only_derived — runs of the registry with no stored span
--   differing    — same key (code, regime, start_date), other end_date or
--                  span_days
-- args:
--   sec_type: value smallint — the scoped static.label_dim sec_type code
WITH r AS (
    SELECT sec_type, code, date, regime,
           lag(regime) OVER (PARTITION BY sec_type, code
                             ORDER BY date) AS prev_regime
    FROM stats.market_regimes
    WHERE sec_type = {{sec_type}}::smallint
), runs AS (
    SELECT *,
           sum((prev_regime IS DISTINCT FROM regime)::int)
               OVER (PARTITION BY sec_type, code ORDER BY date) AS run_id
    FROM r
), islands AS (
    SELECT sec_type, code, regime,
           min(date) AS start_date,
           max(date) AS end_date,
           count(*) AS span_days
    FROM runs
    GROUP BY sec_type, code, regime, run_id
)
SELECT count(*) FILTER (WHERE i.code IS NULL) AS only_stored,
       count(*) FILTER (WHERE s.code IS NULL) AS only_derived,
       count(*) FILTER (WHERE i.code IS NOT NULL AND s.code IS NOT NULL
                          AND (i.end_date <> s.end_date
                               OR i.span_days <> s.span_days)) AS differing
FROM islands i
FULL OUTER JOIN (
    SELECT sec_type, code, regime, start_date, end_date, span_days
    FROM stats.market_regime_spans
    WHERE sec_type = {{sec_type}}::smallint
) s
  ON s.sec_type = i.sec_type AND s.code = i.code
 AND s.regime = i.regime AND s.start_date = i.start_date
