-- Per-strike option positioning profile for ONE underlying on ONE
-- session — the options-walls statistical guide (2026-12-09): every
-- strike of analysis.options_strike_oi_gex on the date with its near-term
-- (<= 45 DTE) call / put / net open interest, the same-strike
-- previous-session change, and the whole-chain gamma exposure. strike_price
-- is in the RAW strike scale (CFFEX index points; ETF venues the x1000 厘
-- scale). An unset date carries no row (the pipeline writes settled
-- sessions only) — the response is then empty. Serves
-- GET /api/analysis/options/strike-profile.
-- args:
--   underlying: value — the underlying code (bare form)
--   date: value — the session date
    SELECT date, underlying_code, strike_price,
           call_oi_45d, put_oi_45d, net_oi_45d,
           call_oi_45d_delta_1d, put_oi_45d_delta_1d, net_oi_45d_delta_1d,
           call_gex, put_gex, net_gex
    FROM analysis.options_strike_oi_gex
    WHERE underlying_code = {{underlying}}
      AND date = {{date}}::date
    ORDER BY strike_price ASC
