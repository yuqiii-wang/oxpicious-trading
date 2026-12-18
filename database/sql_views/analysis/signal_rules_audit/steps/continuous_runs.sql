-- The continuous audit's population: BOTH continuous tiers' dated
-- month-end forecast runs UNIONed with the kind stamped (0 valuation /
-- 1 risk) and the rule type / sub columns normalized. Equity sec_types
-- only (industry / exchange / debt curves are not audited). A run
-- belongs to the year of its RUN DATE (the month end the forecast was
-- made on). Dates ride as epoch float8 (the cudf DB-read convention).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
SELECT 0::smallint AS kind,
       v.code,
       v.sec_type,
       v.valuation_type     AS rule_type,
       v.valuation_sub_type AS rule_sub_type,
       v.target,
       EXTRACT(EPOCH FROM v.date)::float8 AS date_epoch,
       v.horizon,
       v.horizon_rows::int4 AS horizon_rows,
       v.side,
       v.fwd_rows,
       v.fwd_high::float8   AS fwd_high,
       v.fwd_low::float8    AS fwd_low
FROM analysis_signals.valuation_performance v
WHERE v.sec_type = {{sec_type}}::smallint
UNION ALL
SELECT 1::smallint AS kind,
       r.code,
       r.sec_type,
       r.risk_type          AS rule_type,
       r.risk_sub_type      AS rule_sub_type,
       r.target,
       EXTRACT(EPOCH FROM r.date)::float8 AS date_epoch,
       r.horizon,
       r.horizon_rows::int4 AS horizon_rows,
       r.side,
       r.fwd_rows,
       r.fwd_high::float8   AS fwd_high,
       r.fwd_low::float8    AS fwd_low
FROM analysis_signals.risk_performance r
WHERE r.sec_type = {{sec_type}}::smallint
