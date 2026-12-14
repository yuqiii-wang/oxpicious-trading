-- Macro analytics — the CN market response to each 7-day reverse-repo
-- policy-rate step (逆回购降息事件) through 2026-10-30 (the end of the
-- single 7D rate series): the rate before / after and the CGB 10Y yield
-- and CN equity-universe median moves over the event day and the next 20
-- / 60 sessions, measured from the pre-event close. The whole history is
-- served (~10 rows).
-- Serves GET /api/analysis/macro/policy-events
-- args: none
    SELECT e.date,
           e.prev_rate,
           e.new_rate,
           e.change_bp,
           e.cn10_day_bp,
           e.cn10_fwd20_bp,
           e.cn10_fwd60_bp,
           e.eq_day0_pct,
           e.eq_fwd20_pct,
           e.eq_fwd60_pct,
           e.n_codes
    FROM analysis.macro_policy_events e
    ORDER BY e.date ASC
