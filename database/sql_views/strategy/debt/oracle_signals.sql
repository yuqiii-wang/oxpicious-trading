-- Oracle pivot actions for sec_type='debt' (sec_type=4) from
-- analysis.oracle_signals, keyed by '<curve>_<tenor>' code and date.
-- Executed by strategy/factors_and_algos/_oracle/algo.py when sec_type='debt'.
-- args:
--   sec_type_code: value smallint — SEC_TYPE_CODE['debt'] (4)
--   codes: value text[] — '<curve>_<tenor>' series keys
    SELECT code,
           date,
           action AS oracle_action,
           window_days AS oracle_window_days,
           ext_price::float8 AS oracle_ext_price,
           confidence::float8 AS oracle_confidence
    FROM analysis.oracle_signals
    WHERE sec_type = {{sec_type_code}}::smallint
      AND code = ANY({{codes}}::text[])
    ORDER BY code ASC, date ASC
