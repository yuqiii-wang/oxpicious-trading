-- options strike walls / GEX pipeline — the (underlying_code, date)
-- candidate set: every SETTLED session on which the underlying has a
-- contract with standing open interest and a valid strike / spot (the
-- same validity the strike_walls_rows fetch applies — settle > 0 keeps a
-- freshly listed, not-yet-settled session out until its EOD file lands).
-- Rendered by _missing_code_date_pairs against the two target tables'
-- own PKs.
-- args:
--   sec_filter: fragment — the venue filter (empty, or
--       "AND t.underlying_target_type = '<TYPE>'" from
--       _sec_type_where)

        SELECT DISTINCT t.underlying_code,
               extract(epoch from t.date)::float8 AS date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        JOIN stats.options_volume_oi v
          ON v.date = t.date AND v.contract_code = t.contract_code
        WHERE
    k.strike_price > 0
    AND s.underlying_close > 0
    AND s.settle > 0
    AND v.open_interest > 0
          {{sec_filter}}
        ORDER BY t.underlying_code, date
