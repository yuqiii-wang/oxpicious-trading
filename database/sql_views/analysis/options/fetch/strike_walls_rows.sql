-- options strike walls / GEX pipeline — the contract chain with open
-- interest (contracts with standing OI only — zero OI is no wall and no
-- gamma exposure) and the LEFT-joined gamma (NULL where the IV never
-- solved: the OI leg keeps the row, the GEX leg drops it in compute).
-- days_to_expiry drives the near-term wall window; underlying_close is the
-- raw-scale spot (CFFEX index points; ETF venues the x1000 naming scale).
-- SETTLED sessions only (settle > 0 — the vol-index pipeline's validity):
-- an exchange's freshly listed session carries OI before its EOD file
-- lands (SSE's listing-only rows: OI from the pre-close estimator, no
-- settle, no greeks). Stored rows are never rewritten, so such a session
-- must not be written until it has settled.
-- args:
--   sec_filter: fragment — the venue filter (empty, or
--       "AND t.underlying_target_type = '<TYPE>'" from
--       _sec_type_where)

        SELECT
            extract(epoch from t.date)::float8 AS date,
            t.option_type,
            t.underlying_code,
            t.underlying_target_type,
            t.days_to_expiry,
            k.strike_price::float8 AS strike_price,
            v.open_interest::float8 AS open_interest,
            s.underlying_close::float8 AS underlying_close,
            g.gamma::float8 AS gamma
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        JOIN stats.options_volume_oi v
          ON v.date = t.date AND v.contract_code = t.contract_code
        LEFT JOIN stats.options_greeks g
          ON g.date = t.date AND g.contract_code = t.contract_code
        WHERE
    k.strike_price > 0
    AND s.underlying_close > 0
    AND s.settle > 0
    AND v.open_interest > 0
          {{sec_filter}}
        ORDER BY t.underlying_code, t.date, k.strike_price
