-- Per-strike option positioning profile for ONE underlying on ONE
-- session — the options-walls statistical guide (2026-12-09): every
-- strike of analysis.options_strike_oi_gex on the date with its near-term
-- (<= 45 DTE) call / put / net open interest, the same-strike
-- previous-session change, and the whole-chain gamma exposure. strike_price
-- is in the RAW strike scale (CFFEX index points; ETF venues the x1000 厘
-- scale).
-- The page's snapshot picker defaults to the source's newest session,
-- which the analysis pipeline can trail: rows are written by missing
-- (underlying, date) pair for SETTLED sessions only (SSE's official
-- settle publishes with a one-day lag, so the venue's newest session is
-- never the newest analyzable one). The served session is therefore the
-- requested date when written, else the newest written session at or
-- before it — the COALESCE resolves that once against the
-- (underlying_code, date) index (a scalar value pick, not a per-row
-- conditional), and a date with no written session at or before it still
-- serves no rows. Serves GET /api/analysis/options/strike-profile.
-- args:
--   underlying: value — the underlying code (bare form)
--   date: value — the requested session date
    WITH served AS (
        SELECT COALESCE(
            (SELECT max(date) FROM analysis.options_strike_oi_gex
              WHERE underlying_code = {{underlying}}
                AND date = {{date}}::date),
            (SELECT max(date) FROM analysis.options_strike_oi_gex
              WHERE underlying_code = {{underlying}}
                AND date <= {{date}}::date)
        ) AS date
    )
    SELECT t.date, t.underlying_code, t.strike_price,
           t.call_oi_45d, t.put_oi_45d, t.net_oi_45d,
           t.call_oi_45d_delta_1d, t.put_oi_45d_delta_1d, t.net_oi_45d_delta_1d,
           t.call_gex, t.put_gex, t.net_gex
    FROM analysis.options_strike_oi_gex t, served
    WHERE t.underlying_code = {{underlying}}
      AND t.date = served.date
    ORDER BY t.strike_price ASC
