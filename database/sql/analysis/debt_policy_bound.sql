-- ============================================================================
--  Debt Policy Bound (政策利率边界) — the NCD / bond yields' UPPER and
--  LOWER BOUND vs the PBoC policy rate, per ChinaBond yield series and
--  session: the yield's SPREAD to the policy LABEL rate (the 7D OMO
--  reverse-repo policy-rate step through 2026-10-30, then the OVERNIGHT
--  reverse repo's fixed 1.25% from 2026-11-02 — 公告[2026]第13号 moved
--  the main policy rate to the overnight operation; the single-rate MLF
--  record ended 2025-02-25, so MLF bounds nothing anymore), the spread's
--  trailing-504-session band (P + q05 / q95 of the PRIOR sessions'
--  spreads — the point-in-time lower/upper bound lines), the spread's
--  percentile rank inside the trailing window, and — REFACTORED
--  2026-12-13 (temp_scripts/debt_policy_bound_density_study_
--  2026-12-13.py; the shipped Touch machine's stance alternation put
--  1.5 years between events at 0.25-0.45 events/series/yr) — the
--  EPISODE-FIRST HYSTERESIS machine on the rank: BUY the top-zone entry
--  (rank >= 0.85, one signal per episode with 5-row memory), graded
--  band_entry_deep when it opens at >= 0.95 (the measured dy60 −27bp /
--  marker-pct 86 tier); SELL the hysteresis exit when the rank falls
--  back to <= 0.60 while held; the deep_test context marker on a fresh
--  deep press while already held. event_rule carries the fired class
--  (label_dim 'debt_pb_rule'). Credit SP +4.09% (IS +4.00 / OOS +4.54,
--  4/5y, placebo +0.16) vs the Touch's +3.14%; NCD 1.46 ev/y (was
--  0.42); MM-short credit 1.41 ev/y 5/5y. THE TREASURY LEGS (curve
--  'cgb') FIRE NO EVENTS — every CGB machine cell measured
--  placebo-grade (the CGB spread to a 7-day policy rate is a duration
--  premium, not a bound); their rows carry the band/rank context only
--  (stance / event_action / event_rule NULL).
--
--    Table: analysis.debt_policy_bound
--    PK: (curve, tenor, date) — one row per series per published session
--    (the debt_rsi_ranks grain)
--
--  POPULATION
--    analysis.debt_analytics (Python module). ALL INSERTs in Python.
--    Incremental by missing (curve, tenor, date) keys; --force truncates
--    and regenerates. The Short-Term Movs debt panel renders THESE rows
--    (2026-12-06 user-directed "update py logic and sql, ui should do
--    little computation" — the served UI's client-side band/rank/stance
--    evaluator was retired into this pipeline).
--
--  SOURCES
--    stats.debt_credit_curve  the 12 credit curves (incl. 同业存单 ncd_*)
--    stats.debt_treasury      the CGB curve
--    stats.debt_omo           the 7D OMO policy-rate observations
--                             (the 7D leg; the daily overnight 1.25%
--                             rides the same columns from 2026-11-02)
--
--  Studies: temp_scripts/debt_policy_bounds_stage{1,2,2b}_2026-12-06.py
--  (the anchor: strict T+1, time-shift placebo, marker audit) +
--  temp_scripts/debt_policy_bound_density_study_2026-12-13.py (the
--  machine grid, the composed candidates, the honest negatives).
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each ChinaBond yield series' spread to the PBoC policy rate per session with its trailing band bounds, percentile rank and the episode-first hysteresis machine on the rank (top-zone BUY entry graded deep / the 0.60 hysteresis SELL exit / the deep-test marker — credit, NCD and money-market legs only; treasury legs carry the context) — the policy-bound signal behind the Short-Term Movs panel's Policy Bound type.
-- tags: debt, 债券, policy bound, 政策利率边界, policy rate, 政策利率, omo, 逆回购, overnight reverse repo, 隔夜逆回购, ncd, 同业存单, yield bound, 收益率上下界, 利率走廊, spread, 利差, band, 通道, cgb, 国债, credit curve, 信用债, signal, 信号, stance, 立场

CREATE TABLE IF NOT EXISTS analysis.debt_policy_bound (
    curve                  TEXT          NOT NULL,  -- the curve key (static.debt_classification.code: cgb / mtn_aaa / ncd_aaa / ...)
    tenor                  SMALLINT      NOT NULL,  -- the 'bond_tenor' label code (ascending maturity)
    date                   DATE          NOT NULL,  -- the published session

    yield_pct              NUMERIC(8,4)  NOT NULL,  -- the series' yield, %
    policy_rate            NUMERIC(8,4),            -- the policy LABEL rate P on the date (the 7D OMO step, then the overnight 1.25%), %; NULL before the first observation / past its carry
    spread_bp              NUMERIC(10,4),           -- (yield_pct − policy_rate) × 100, bp; NULL where P is
    band_lower_pct         NUMERIC(8,4),            -- the LOWER bound: P + q05 of the PRIOR 504 sessions' spreads (yield units); NULL in the window warm-up
    band_upper_pct         NUMERIC(8,4),            -- the UPPER bound: P + q95 of the PRIOR 504 sessions' spreads
    spread_rank            NUMERIC(8,6),            -- the spread's percentile rank inside the trailing 504 sessions (inclusive, min 404 observed); NULL in the warm-up
    zone_top_peak_rank     NUMERIC(8,6),            -- the running peak rank of the current/last top-zone visit (the BUY event's Extreme)
    zone_floor_trough_rank NUMERIC(8,6),            -- the running trough rank of the current/last floor-zone visit (the SELL event's Extreme)
    stance                 SMALLINT,                -- the hysteresis machine's state — label_dim 'action' code (0 buy = held | 1 sell = flat); NULL before the 120-row warm-up AND on the treasury legs
    event_action           SMALLINT,                -- the emitted trigger day's action — label_dim 'action' code (0 buy | 1 sell); NULL on every non-event session
    event_rule             SMALLINT,                -- the fired rule class — label_dim 'debt_pb_rule' code (0 band_entry | 1 band_entry_deep | 2 hyst_exit | 3 deep_test); non-NULL only where event_action is non-NULL

    CONSTRAINT pk_debt_policy_bound PRIMARY KEY (curve, tenor, date)
);

CREATE INDEX IF NOT EXISTS idx_debt_policy_bound_series
    ON analysis.debt_policy_bound (curve, tenor, date);

COMMENT ON TABLE  analysis.debt_policy_bound IS 'The policy-bound signal (政策利率边界) per ChinaBond yield series per session: the yield''s spread to the PBoC policy LABEL rate (the 7D OMO reverse-repo policy-rate step through 2026-10-30, then the daily overnight reverse repo''s fixed 1.25% from 2026-11-02 — the MLF single-rate record ended 2025-02-25 and bounds nothing), its trailing-504-session lower/upper bound lines (P + q05/q95 of the PRIOR sessions'' spreads), the spread''s percentile rank, and the episode-first hysteresis machine on the rank (2026-12-13 density study: BUY the top-zone entry >= 85% graded deep at >= 95%, SELL the hysteresis exit <= 60%, the deep-test marker while held — credit / NCD / money-market legs only; treasury legs carry the context, their machine cells measured placebo-grade). Built by analysis.debt_analytics; renders the Short-Term Movs panel''s Policy Bound type; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_policy_bound.curve                  IS 'The curve key (static.debt_classification.code): cgb or one of the 12 ChinaBond credit curves (mtn_* / lgbv_* / t2_* / ncd_*).';
COMMENT ON COLUMN analysis.debt_policy_bound.tenor                  IS 'The ''bond_tenor'' label code — ORDER BY tenor is the term structure.';
COMMENT ON COLUMN analysis.debt_policy_bound.date                   IS 'The published session (one row per series per session where the yield publishes).';
COMMENT ON COLUMN analysis.debt_policy_bound.yield_pct              IS 'The series'' ChinaBond yield on the date, %.';
COMMENT ON COLUMN analysis.debt_policy_bound.policy_rate            IS 'The policy LABEL rate P on the date, %: the 7D OMO reverse-repo policy-rate step (the latest 7D-leg observation on or before the date, carried at most 62 calendar days — the NCD-vs-policy gauge''s step construction). From 2026-11-02 the daily overnight reverse repo''s fixed 1.25% (公告[2026]第13号 re-anchored the main policy rate to the overnight operation) feeds the same observations, so P continues at 1.25. NULL before the first observation (2020-02-03) or past its carry.';
COMMENT ON COLUMN analysis.debt_policy_bound.spread_bp              IS '(yield_pct − policy_rate) × 100, bp. The NCD reading: since 2024-01 the 1Y AAA NCD has not closed below policy (the 2026 minimum +0.3bp sat right before the re-anchor); 2020-22 saw spreads to −63bp. NULL where policy_rate is.';
COMMENT ON COLUMN analysis.debt_policy_bound.band_lower_pct         IS 'The LOWER bound line in yield units: P + q05 of the PRIOR 504 sessions'' spreads (strictly causal — today excluded; NULL until 404 finite spreads sit in the prior window). A yield AT its floor line = the compressed extreme (the debt axiom''s SELL side).';
COMMENT ON COLUMN analysis.debt_policy_bound.band_upper_pct         IS 'The UPPER bound line in yield units: P + q95 of the PRIOR 504 sessions'' spreads. A yield AT its top line = the stretched extreme (the debt axiom''s BUY side).';
COMMENT ON COLUMN analysis.debt_policy_bound.spread_rank            IS 'The spread''s percentile rank inside the trailing 504 sessions (inclusive window, pandas rolling-rank semantics; NULL until 404 finite spreads sit in the window). >= 0.85 = the top zone (the BUY entry), <= 0.60 = the hysteresis exit zone, >= 0.95 = the deep tier.';
COMMENT ON COLUMN analysis.debt_policy_bound.zone_top_peak_rank     IS 'The running peak rank of the current/last top-zone visit (resets the session after leaving the zone) — the BUY event''s Extreme evidence.';
COMMENT ON COLUMN analysis.debt_policy_bound.zone_floor_trough_rank IS 'The running trough rank of the current/last floor-zone visit — the floor-side Extreme context gauge.';
COMMENT ON COLUMN analysis.debt_policy_bound.stance                 IS 'The hysteresis machine''s state — label_dim ''action'' code (0 buy = held from a band_entry until the hyst_exit | 1 sell = flat). The stance starts (sell = the not-held default) at the 120-row warm-up; NULL before it AND on the treasury legs (curve cgb fires no machine — its cells measured placebo-grade).';
COMMENT ON COLUMN analysis.debt_policy_bound.event_action           IS 'The emitted trigger day''s action — label_dim ''action'' code (0 buy | 1 sell): the episode-first top-zone entry (BUY), the hysteresis exit (SELL), or the deep-test context marker (BUY reading, stance-neutral). NULL on every non-event session and on the treasury legs.';
COMMENT ON COLUMN analysis.debt_policy_bound.event_rule             IS 'The fired rule class — label_dim ''debt_pb_rule'' code: 0 band_entry (the top-zone entry), 1 band_entry_deep (the entry opening at the deep tier >= 0.95), 2 hyst_exit (the hysteresis exit at <= 0.60), 3 deep_test (a fresh deep press while held — context). Non-NULL only where event_action is non-NULL. Reference events: temp_scripts/debt_policy_bound_density_study_2026-12-13.py''s SECTION 4 logs.';
