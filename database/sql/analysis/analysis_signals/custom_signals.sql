-- ============================================================================
--  Custom SIGNALS — the CUSTOM rules tier's EVENT history (the
--  history_signals analog), one row per fired trigger.
--  Table: analysis_signals.custom_signals
--    PK: (code, sec_type, signal_type, signal_sub_type, date)
--
--  One row per fired trigger of an analysis_signals.custom_rules rule
--  (2026-12-10; second rule 2026-12-11; third rule ema6_slope_
--  deacceleration 2026-12-12 — as the SELL-ONLY ema6_slope_drop,
--  renamed + given the BUY mirror the same day; the turn sub rule
--  ema6_slope_turn REMOVED 2026-12-12, user-directed).
--  open_close_gap: the small-body day that closes a qualifying
--  down/up-semantics stretch. ema6_slope_gap: the narrow-gap day
--  (< 0.4σ) inside a >=5-day consistent EMA6-slope stretch (sell after
--  the rising stretch, buy after the falling one — cutoff_date = the
--  stretch's first day, side_share = 1.0, consistent by construction).
--  THE TWO GAP RULES' TRIGGER-DAY CONDITIONS (the 2026-12-13 rule
--  study, user-directed "study improvements ... by adding more
--  conditions to improve signal performance ... within 20% signal
--  count changes"): the episode's FIRST quiet / narrow day decides —
--  the BUY day must not close in the top 20% of its range ((close -
--  low) / (high - low) < 0.80), the SELL day's turnover must stay under
--  1.35x its own trailing 20-row mean (the day included); a failing
--  day emits NOTHING for that episode (re-timing the fire to the next
--  quiet day re-adds the measured bad days), a missing reading never
--  drops.
--  ema6_slope_deacceleration: the BIG-gap day (> 1.0σ) after a >=2-day
--  stretch of EMA6 slope ABOVE (sell) / BELOW (buy) its own trailing
--  255-row average, on the real deacceleration of the stretch's side
--  (the curvature — the slope's own one-row change — turned AGAINST
--  it beyond the noise floor: negative on the above-average climb =
--  the rollover SELL, positive on the below-average decline = the
--  BUY mirror) — cutoff_date = the above/below-average stretch's
--  first day, side_share = the stretch's above/below-average-day
--  share; every qualifying day fires. TWO TRIGGER
--  ADJUSTMENTS (2026-12-12 study): the BUY fires only after a real
--  recent decline (the 5-day EMA6 move <= -2%) and the SELL skips the
--  rollover of an extended rally (10-day EMA6 move >= 4%) unless the
--  climb is a vertical spike (its stretch's mean slope >= 2σ of the
--  slope's own trailing sigma). THE 2026-12-13 RULE STUDY's conditions:
--  the stretch tolerates ONE skipped day (a pause inside the run — its
--  cutoff / length count that day, side_share < 1); the SELL's big day
--  must ALSO move > 1σ close-to-close; the BUY's turn may have
--  happened on the day before the big day over an UNBROKEN stretch,
--  and the BUY needs the 10-day EMA6 move <= -3% and a close below 85%
--  of the day's range. A same-day buy +
--  sell pair is LEGAL — the two sides' qualifying stretches are
--  different windows, and a day can carry BOTH semantics (a gap-down
--  open that recovers partially: close > open AND big = up-semantics,
--  close < prev close = down-semantics), so one window can hold >=60%
--  down days while another holds >=60% up days ending on the same
--  small-body date (first hit 2026-12-10: 000012 @ 2020-09-17 — the
--  no-action PK claim was measured wrong) — action IS a PK member.
--  no_jump (2026-12-13, user-directed "no action of sell nor buy if
--  close to close has a large gap"): the tier's NO-ACTION rule — a
--  day whose CLOSE-TO-CLOSE gap (|close - prev close| against its own
--  trailing 2-year σ — the CLOSE gauge alone) reads BEYOND 4.5σ fires
--  BOTH sides at a fixed NEGATIVE confidence: NO BUY and NO SELL,
--  never the inverse action; direction-neutral (an up jump and a down
--  jump alike), every qualifying day fires. The bar was set by the
--  2-year audit (2024-12-11..2026-12-11 over the index / ETF /
--  important-stock scopes): the SMALLEST bar whose jump days stay
--  within 3% of the days in every scope AND whose next jump day comes
--  within 5 traded rows at least twice as often as on the other days.
--  THE EX-RIGHTS GUARD: a close-to-close move the board's daily limit
--  cannot produce (a bonus-share ex-date in the unadjusted stock
--  series — the stock_adjustment table is empty) is NO reading: not a
--  jump day, and its gap stays out of the trailing σ (the σ it poisoned
--  had been suppressing real jump days).
--  THE ONE-SIDED NO-ACTION RULES (6605..6609, 2026-12-13, user-directed
--  "study and add history 5d or more day ema and ohlc and close to
--  close gap as prior knowledge to make no action decision ... increase
--  more actions ... implement as sub signal rules in custom signals"):
--  the PRIOR KNOWLEDGE on a jump day — the earlier days' EMA6 move over
--  the prior 5 traded rows (the day excluded), the day's turnover vs its
--  own prior 252-row mean, the ETF breadth (the share of the universe's
--  codes jumping the same way that date) — decides the side; each rule
--  fires its ONE declined side at the same fixed NEGATIVE confidence
--  where that action measured a loss, and leaves the other side free:
--  no_capitulation_sell NO SELL on the DOWN jump that reverts,
--  no_breakout_sell NO SELL on the UP jump that continues,
--  no_climax_buy NO BUY on an index up jump on a volume climax,
--  no_lone_jump_buy NO BUY on an ETF jump the market did not join, and
--  no_panic_sell NO SELL on an ETF NON-jump day >= 3% below its EMA6
--  (the usual rule beyond the jump day). A jump day no reading resolves
--  stays under no_jump (both sides); a missing reading never selects.
--  THE CONFLICT NO-ACTION RULES (6610..6611, 2026-12-16, user-directed
--  "investigate strategy singleton custom no action, there are only a
--  few no action signals, study more to populate more no action; ok to
--  add compounding to study signal combination; study existing no
--  action rules to understand general purposes of the no action which
--  should be to avoid buy/sell with already missed opportunities"): the
--  COMPOUNDING CANCEL lens as a mark — on a day a POSITIVE custom rule
--  fired (the run's own three positive rules), an OPPOSITE-side
--  REGULAR-family signal (analysis_signals.history_signals,
--  confidence >= 0) fired the SAME day on the same security; each rule
--  fires its ONE declined side at the fixed NEGATIVE confidence:
--  no_conflict_buy NO BUY on a custom BUY fire the day a regular SELL
--  signal fired (a top-tail day wearing the reversal's costume — the
--  rebound is already gone; index -39bp date-equal on 5 of 6 lenses,
--  etf -40 / 6 of 6, stock -60 / 6 of 6), no_conflict_sell NO SELL on
--  a custom SELL fire the day a regular BUY signal fired (a washout
--  day — the exit's top is behind it; index -39bp date-equal 6 of 6,
--  etf -85 t -12.8, stock -128 t -12.1). The marked cohorts fail their
--  own side's gate everywhere; the same-side co-fire is the
--  confirmation control (never a mark); the lateness states (extreme
--  age, prev-window distance, day chase, self recency) measured out.
--
--  signal            — the trigger day's gap in σ units (the LARGER of
--                      its two gauge readings: |close - open| / σ_body,
--                      |close - prev close| / σ_close); the bar it
--                      fires under is signal_reference (the rule's own
--                      bar — 0.6 open_close_gap / 0.4 ema6_slope_gap).
--                      ema6_slope_deacceleration fires BEYOND its bar
--                      (the big-gap trigger): signal = the trigger
--                      day's gap in σ units, reference 1.0 — the
--                      excess is POSITIVE on every fire. no_jump reads
--                      the CLOSE gauge ALONE (|close - prev close| /
--                      σ_close) and fires BEYOND its bar too (4.5σ):
--                      signal = the day's close-to-close gap in σ
--                      units, reference 4.5 — excess POSITIVE. The
--                      one-sided jump-day rules (6605..6608) record the
--                      same close reading against 4.5; no_panic_sell
--                      (6609) records the close's distance BELOW its
--                      EMA6 in % against its bar 3 — excess POSITIVE.
--                      The conflict rules (6610..6611) record the day's
--                      gap reading (the larger gauge) against 0.0 —
--                      excess POSITIVE (a severity hint on the
--                      conflicted day).
--  trend             — the FIRE DAY's trend state (analysis.trends
--                      attach_trend; 0 top / 1 bottom / 2 rise /
--                      3 fall / 5 unknown — the cell bucket the event
--                      measured into; context, not a PK member: one
--                      fire per (date, action) already).
--  cutoff_date       — the qualifying stretch's first day (the rule's
--                      "cutoff date"): open_close_gap — the most recent
--                      ≥5-traded-day window ending at the trigger day
--                      whose down/up-gap-day share ≥ 0.60, maximally
--                      extended backward; the EMA6 rules — the first day
--                      of the ≥5-day consistent EMA6-slope run ending
--                      the day BEFORE the trigger (the deacceleration
--                      rule: the first day of its ≥2-day above/below-
--                      average run — since the 2026-12-13 rule study
--                      possibly wrapping one skipped day: the stretch's
--                      span). stretch_days = the
--                      window length, side_share = the stretch's
--                      down (buy) / up (sell) directional-gap-day share
--                      (ema6_slope_gap: 1.0 — consistent by
--                      construction; ema6_slope_deacceleration: the
--                      above/below-average-day share, 1.0 on an
--                      unbroken run). no_jump: cutoff_date = the
--                      PREVIOUS jump day of the code (its first jump
--                      day: the day itself), stretch_days = the traded
--                      rows from it to this one inclusive, side_share =
--                      the jump-day share of that spacing window (2 /
--                      stretch_days — consecutive jump days are its
--                      only jump days; 1.0 at a first jump). The
--                      one-sided jump-day rules (6605..6608) read the
--                      same spacing; no_panic_sell (6609): cutoff_date =
--                      the code's previous day in the panic state
--                      (itself at the first), the same spacing fields.
--                      The conflict rules (6610..6611): cutoff_date =
--                      the code's previous CONFLICT day (itself at the
--                      first), the same spacing fields.
--  confidence        — integer basis points like history_signals
--                      (10000 = 100%): since the 2026-12-12 confidence
--                      tiers the MEASURED edge of the fire's strength
--                      tier — the tier's mean sign-aligned forward
--                      blend x100 on the row's sec_type (the signal
--                      tier's confidence-base convention; the ladder
--                      rides the rule row's rule_params.confidence):
--                      ema6_slope_deacceleration BUY = the 5-day EMA6
--                      drop band x the turn's strength, its SELL = the
--                      ordered established < partial turn < young full
--                      < steep-spike full ladder, the gap rules = the
--                      stretch length. Clamped like the signal tier:
--                      [0, 10000]; NEGATIVE (NO BUY / NO SELL) only
--                      below the -200bp reject bar, the silent band
--                      between records 0 = unproven (no measured tier
--                      reaches the bar). no_jump: every fire records the
--                      FIXED NEGATIVE confidence -150bp on both sides
--                      (NO BUY / NO SELL — the no-action marker, a
--                      severity hint, not a measured edge; the clamp
--                      above governs measured tiers). The one-sided
--                      no-action rules (6605..6609) record the same
--                      fixed -150bp on their one declined side, as do
--                      the conflict rules (6610..6611).
--
--  POPULATION: analysis.analysis_signals.custom — incremental upsert
--  past each code's stored max(date) (the computation is deterministic
--  from the code's full history, so only the new tail is new);
--  --force purges the run's (sec_type[, codes]) scope and COPY-rebuilds.
--  All INSERTs in Python per project rule.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.custom_signals
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The fired-event history of the custom rules tier — one row per fired trigger day of a custom rule (open_close_gap: the small-body day closing a qualifying down or up-semantics stretch; ema6_slope_gap: the narrow-gap day inside a consistent EMA6-slope stretch; ema6_slope_deacceleration: the big-gap day after a >=2-day above/below-average EMA6-slope stretch on the real rollover / deacceleration of the curve; no_jump: both the NO BUY and the NO SELL row of a large close-to-close jump day; the one-sided no-action rules: one declined row on the days the prior knowledge resolved — no_capitulation_sell / no_breakout_sell / no_climax_buy / no_lone_jump_buy on a jump day, no_panic_sell on an ETF non-jump day far below its EMA6; the conflict no-action rules: one declined row on a positive custom fire's day whose opposite-side regular-family signal fired the same day — no_conflict_buy a NO BUY row, no_conflict_sell a NO SELL row), carrying the fire-day trend state, the stretch's cutoff date and share.
-- tags: custom signal, 自定义信号, custom signal history, 自定义信号历史, open close gap, 开收缺口, ema6 slope, 六日指数均线, narrow gap, 窄缺口, slope deacceleration, 斜率减速, no jump, 不追大波动, jump day, 大幅波动日, no action, 不操作, next extreme, 下一个极端, no capitulation sell, 不恐慌卖出, no breakout sell, 不卖突破, volume climax, 放量, no lone jump buy, 孤立跳变, no panic sell, 恐慌卖出, cutoff date, 起始日, stretch, 连续, trend stretch, 趋势段, trigger, 触发, signal history, 信号历史, trend, 趋势

CREATE TABLE IF NOT EXISTS analysis_signals.custom_signals (
    code             TEXT             NOT NULL,
    sec_type         SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type      SMALLINT         NOT NULL,  -- label code (static.label_dim 'signal_type'): 20=custom
    signal_sub_type  SMALLINT         NOT NULL,  -- label code (static.label_dim 'signal_sub_type'): 6600=open_close_gap 6601=ema6_slope_gap 6603=ema6_slope_deacceleration 6604=no_jump 6605=no_capitulation_sell 6606=no_breakout_sell 6607=no_climax_buy 6608=no_lone_jump_buy 6609=no_panic_sell 6610=no_conflict_buy 6611=no_conflict_sell
    date             DATE             NOT NULL,  -- the trigger day (the small-gap day / the big-gap deacceleration day / the jump day / the ETF panic-sell day)
    action           SMALLINT         NOT NULL,  -- label code (static.label_dim 'action'): 0=buy 1=sell
    trend            SMALLINT         NOT NULL,  -- label code (static.label_dim 'trend'): the FIRE DAY's state — 0 top | 1 bottom | 2 rise | 3 fall | 5 unknown (4 'all' is the rules-tier POOLED stamp only, never a day state)
    signal           NUMERIC(16,6)    NOT NULL,  -- the day's gap in σ units (|close - open| / σ_gap, the larger gauge; no_jump + the one-sided jump-day rules: the close-to-close gauge alone; no_panic_sell: the close's distance below its EMA6 in %)
    signal_reference NUMERIC(14,6)    NOT NULL,  -- the bar the trigger reads against (0.6 / 0.4 the gap rules — fires UNDER it; 1.0 ema6_slope_deacceleration / 4.5 the no-action jump-day rules — fires BEYOND it; 3 no_panic_sell — % below the EMA6)
    cutoff_date      DATE             NOT NULL,  -- the qualifying stretch's first day (no_jump + the one-sided jump-day rules: the previous jump day; no_panic_sell: the previous day in the panic state)
    stretch_days     INTEGER          NOT NULL,  -- the stretch window's traded-day length (>= 5; ema6_slope_deacceleration >= 2; no_jump: the rows since the previous jump)
    side_share       FLOAT8           NOT NULL,  -- the stretch's down (buy) / up (sell) semantics share (>= 0.60; ema6_slope_gap: 1.0; ema6_slope_deacceleration: the above/below-average-day share, 1.0 on an unbroken run; no_jump: the jump-day share of the spacing window)
    confidence       INTEGER          NOT NULL DEFAULT 100,
    created_at       TIMESTAMP        NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_custom_signals PRIMARY KEY (code, sec_type, signal_type, signal_sub_type, date, action),
    CONSTRAINT chk_custom_signals_sec_type    CHECK (sec_type IN (0, 1, 2)),
    CONSTRAINT chk_custom_signals_signal_type CHECK (signal_type = 20),
    CONSTRAINT chk_custom_signals_trend       CHECK (trend BETWEEN 0 AND 5),  -- the fire-day state; 4 'all' never occurs here
    CONSTRAINT chk_custom_signals_action      CHECK (action IN (0, 1))
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_signals', 'custom_signals', 16);

CREATE INDEX IF NOT EXISTS idx_custom_signals_date
    ON analysis_signals.custom_signals (sec_type, signal_type, date);

-- Family-census covering index — the SIGNAL TAGS menu's custom leg
-- (database/sql_views/strategy/signal-families/signal_families.sql):
-- sec_type-first entries ordered (signal_type, code, date) with the
-- leg's filter column in INCLUDE, so the whole-universe family census
-- (the menu has NO code/date candidate set by design) is an INDEX-ONLY
-- ordered scan — GROUP BY signal_type + count(DISTINCT code) consumes
-- the index order, no heap pass, no disk sort (the history_signals leg
-- got the same treatment the same day; see that file's index banner).
CREATE INDEX IF NOT EXISTS idx_custom_signals_family_census
    ON analysis_signals.custom_signals (sec_type, signal_type, code, date)
    INCLUDE (confidence);

COMMENT ON TABLE  analysis_signals.custom_signals IS 'The fired-event history of the CUSTOM rules tier (2026-12-10; second rule 2026-12-11; third rule 2026-12-12) — the history_signals analog for the Custom page: one row per fired trigger of an analysis_signals.custom_rules rule. open_close_gap (6600, v3): the QUIET day (the day''s gap — the larger of its open-to-close and close-to-close moves, each in its own trailing 2-year (510-row) σ, shifted 1 — below 0.6σ; the σ gauges widened from the trailing year 2026-12-13, user-directed std-lookback restudy) that closes a ≥5-traded-day stretch with ≥60% down-gap days (BUY) / up-gap days (SELL, exit timing) containing a displacement (≥1 day >1.25σ or ≥2 days >1σ, either gauge, direction-neutral). ema6_slope_gap (6601): the NARROW-gap day (the same gap reading below 0.4σ) inside a ≥5-day consistent EMA6-slope stretch ending the day before the trigger — SELL after the rising stretch, BUY after the falling one. Since the 2026-12-13 rule study (user-directed "study improvements ... by adding more conditions to improve signal performance ... within 20% signal count changes") both gap rules'' first quiet / narrow day must pass a TRIGGER-DAY condition (the episode''s first day decides — a failing one emits nothing, a missing reading never drops): the BUY day closes below 80% of its range, the SELL day''s turnover stays under 1.35x its own trailing 20-row mean (the day included). ema6_slope_deacceleration (6603, 2026-12-12 as the SELL-ONLY ema6_slope_drop; renamed + given the BUY mirror the same day, user-directed — the turn sub type 6602 ema6_slope_turn REMOVED the same day): the BIG-gap day (the same gap reading above 1.0σ) after a ≥2-day stretch of EMA6 slope ABOVE (sell) / BELOW (buy) its own trailing 255-row average — shifted 1, the day''s own slope never enters its own average — on the real deacceleration of the stretch''s side (the curvature — the slope''s own one-row change — turned AGAINST it beyond a 0.002%-of-close noise floor: NEGATIVE on the above-average climb = the rollover SELL / exit timing, POSITIVE on the below-average decline = the BUY mirror / reversal; an accelerating or almost-unchanged day never fires; since the 2026-12-12 study the BUY fires only after a real recent decline — the 5-day EMA6 move <= -2% — and the SELL skips the rollover of an extended rally — the 10-day EMA6 move >= 4% — unless the climb is a vertical spike, its stretch''s mean slope >= 2σ of the slope''s own trailing sigma; since the 2026-12-13 rule study the stretch tolerates ONE skipped day — a pause inside the run, its cutoff / length / share count it — the SELL''s big day must ALSO move > 1σ close-to-close, and the BUY''s turn may sit on the day before the big day over an UNBROKEN stretch, with the 10-day EMA6 move <= -3% and the close below 85% of the day''s range). Every fire of the three gap / EMA6 rules records the measured edge (bp) of its strength tier (2026-12-12 — config.CONF_BP, the ladder on the rule row''s rule_params.confidence; the signal tier''s clamps: NO BUY / NO SELL only below the -2% reject bar, the silent band records 0). no_jump (6604, 2026-12-13, user-directed "no action of sell nor buy if close to close has a large gap"): the NO-ACTION rule — a day whose CLOSE-TO-CLOSE gap (the close gauge ALONE: |close - prev close| against its own trailing 2-year (510-row) σ, min 60, shifted 1) reads BEYOND 4.5σ fires BOTH sides (buy + sell) at the fixed NEGATIVE confidence -150bp: NO BUY and NO SELL, never the inverse action, direction-neutral; the bar was set by the 2-year audit (2024-12-11..2026-12-11 over the index / ETF / important-stock scopes: the smallest bar whose jump days stay within 3% of the days in every scope AND whose next jump day comes within 5 traded rows at least twice as often as on the other days — 33..47% vs 6..9%, every calendar year 2020..2026); the rule row carries that audit, the security''s own near-extreme evidence and the measured cost of acting on its jump days. THE ONE-SIDED NO-ACTION RULES (6605..6609, 2026-12-13, user-directed "study and add history 5d or more day ema and ohlc and close to close gap as prior knowledge to make no action decision ... increase more actions ... implement as sub signal rules in custom signals"): the PRIOR KNOWLEDGE on a jump day — the earlier days'' EMA6 move over the prior 5 traded rows (the day excluded), the day''s turnover vs its own prior 252-row mean, the ETF breadth (the share of the universe''s codes jumping the same way that date) — decides the side; each rule fires its ONE declined side at the same fixed -150bp where that action measured a loss on >= 5 of six lenses (row mean / row hit / date-equal mean / the <= 2022 and >= 2023 halves / >= 2/3 of the years) and leaves the other side free: no_capitulation_sell (6605) NO SELL on the DOWN jump that REVERTS (index: turnover < 1.6x its normal or EMA6 <= -4% over the prior 5 rows; stock: after such a fall; ETF: a down jump the market joined, or a lone one without a large rise), no_breakout_sell (6606) NO SELL on the UP jump that CONTINUES (index: under the 3x volume-climax bar; stock: any up jump; ETF: an up jump the market joined that does not land on an observed large rise), no_climax_buy (6607) NO BUY on an index up jump on a volume climax (turnover >= 3x its normal), no_lone_jump_buy (6608) NO BUY on an ETF jump the market did not join (< 5% of the universe the same way — an up jump, or a down jump after an observed large rise), no_panic_sell (6609) NO SELL on an ETF NON-jump day whose close sits >= 3% below its EMA6; a jump day no reading resolves stays under no_jump on both sides. THE CONFLICT NO-ACTION RULES (6610..6611, 2026-12-16, user-directed "study more to populate more no action; ok to add compounding to study signal combination"): the COMPOUNDING CANCEL lens as a mark — on a day a POSITIVE custom rule fired, an OPPOSITE-side REGULAR-family signal (analysis_signals.history_signals, confidence >= 0) fired the SAME day on the same security; each rule fires its ONE declined side at the fixed -150bp where that action measured a loss on the same six lenses: no_conflict_buy (6610) NO BUY on a custom BUY fire the day a regular SELL signal fired (a top-tail day wearing the reversal''s costume — the rebound is already gone; index -39bp date-equal on 5 of 6 lenses, etf -40 / 6 of 6, stock -60 / 6 of 6), no_conflict_sell (6611) NO SELL on a custom SELL fire the day a regular BUY signal fired (a washout day — the exit''s top is behind it; index -39bp date-equal 6 of 6, etf -85 t -12.8, stock -128 t -12.1); the marked cohorts fail their own side''s gate everywhere, the kept populations measure positive, the same-side co-fire is the confirmation control (never a mark), the lateness states measured out. One signal per qualifying stretch for the gap rules (the first qualifying day inside a run); the deacceleration rule fires every qualifying day; no_jump fires every DIRECTION-NEUTRAL jump day on BOTH sides (since the one-sided no-action rules the same day); the one-sided rules and the conflict rules fire their one declined side on every day they resolve. A same-day buy + sell pair is legal — the sides'' stretches are different windows — action is a PK member. Built by analysis.analysis_signals.custom: incremental upsert past the table''s max(date) on the PK, --force purges the scope and COPY-rebuilds.';
COMMENT ON COLUMN analysis_signals.custom_signals.code             IS 'The security code in its STORED form (bare for index / etf, exchange-suffixed for stock).';
COMMENT ON COLUMN analysis_signals.custom_signals.sec_type         IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock.';
COMMENT ON COLUMN analysis_signals.custom_signals.signal_type      IS 'The SIGNAL TYPE as its static.label_dim (''signal_type'' domain) SMALLINT code: 20 = custom.';
COMMENT ON COLUMN analysis_signals.custom_signals.signal_sub_type  IS 'The SIGNAL SUB TYPE as its static.label_dim (''signal_sub_type'' domain) SMALLINT code — WHICH custom rule fired: 6600 = open_close_gap, 6601 = ema6_slope_gap, 6603 = ema6_slope_deacceleration (the turn sub type 6602 ema6_slope_turn was REMOVED 2026-12-12, user-directed; 6604 = no_jump, 2026-12-13 — the NO-ACTION rule, the direction-neutral jump days on both sides at negative confidence; 6605..6609 = the ONE-SIDED no-action rules, the same day — no_capitulation_sell / no_breakout_sell / no_climax_buy / no_lone_jump_buy on a resolved jump day, no_panic_sell on an ETF non-jump day far below its EMA6, each its one declined side at negative confidence; 6610..6611 = the CONFLICT no-action rules, 2026-12-16 — no_conflict_buy / no_conflict_sell on a positive custom fire''s day whose opposite-side regular-family signal fired the same day, each its one declined side at negative confidence).';
COMMENT ON COLUMN analysis_signals.custom_signals.date             IS 'The trigger day — the qualifying day the rule fires on (open_close_gap: the small-gap day closing the stretch; ema6_slope_gap: the narrow-gap day inside the stretch; ema6_slope_deacceleration: the big-gap day on the deaccelerating run; one signal per stretch episode for the gap rules, every qualifying day for the deacceleration rule, per side; no_jump: the direction-neutral jump day, one NO BUY + one NO SELL row; the one-sided jump-day rules 6605..6608: the resolved jump day, one declined row; no_panic_sell: an ETF non-jump day >= 3% below its EMA6).';
COMMENT ON COLUMN analysis_signals.custom_signals.action           IS 'The ACTION as its static.label_dim (''action'' domain) SMALLINT code: 0 = buy, 1 = sell — the stretch each side fades is the rule''s own (open_close_gap: buy the down-stretch reversal / sell the up-stretch exit; ema6_slope_gap: sell the rising-EMA6-stretch fade / buy the falling-EMA6 reversal; ema6_slope_deacceleration: SELL the above-average climb''s rollover / BUY the below-average decline''s deacceleration — the 2026-12-12 user-directed mirror; no_jump: the DECLINED side — a buy row reads NO BUY and a sell row NO SELL through its NEGATIVE confidence, the same advice against the action on both rows; the one-sided no-action rules 6605..6609: their one DECLINED side — a NO SELL row on no_capitulation_sell / no_breakout_sell / no_panic_sell, a NO BUY row on no_climax_buy / no_lone_jump_buy; the conflict no-action rules 6610..6611: their one DECLINED side — no_conflict_buy a NO BUY row, no_conflict_sell a NO SELL row).';
COMMENT ON COLUMN analysis_signals.custom_signals.trend            IS 'The FIRE DAY''s TREND state as its static.label_dim (''trend'' domain) SMALLINT code: 0 = top, 1 = bottom, 2 = rise, 3 = fall, 5 = unknown (the analysis.trends classification in force on the trigger day — the rule CELL''s bucket the event measured into; context for the history panel, not a PK member).';
COMMENT ON COLUMN analysis_signals.custom_signals.signal           IS 'The trigger day''s gap in σ units — the LARGER of its two gauge readings (|close - open| / σ_body, |close - prev close| / σ_close; each σ the trailing 2-year (510-row) std of that gauge''s own magnitudes, min 60, shifted 1 — widened from the trailing year 2026-12-13, user-directed std-lookback restudy). Fires UNDER the rule''s own bar for the gap rules (both gauges quiet), BEYOND it for ema6_slope_deacceleration (the big-gap day) and for no_jump (the CLOSE gauge ALONE — |close - prev close| / σ_close — on the jump day; behind the EX-RIGHTS GUARD: a move the board''s daily limit cannot produce — a bonus-share ex-date in the unadjusted stock series — is no reading, so no row); the one-sided jump-day rules 6605..6608 record the same close reading; no_panic_sell (6609) records the close''s distance BELOW its EMA6 in % against its bar 3; the conflict rules (6610..6611) record the day''s gap reading (the larger gauge) — a severity hint on the conflicted day — excess POSITIVE too.';
COMMENT ON COLUMN analysis_signals.custom_signals.signal_reference IS 'The bar the trigger reads against (the rule''s own — 0.6 open_close_gap / 0.4 ema6_slope_gap / 1.0 ema6_slope_deacceleration / 4.5 the no-action jump-day rules, σ units; 3 no_panic_sell — % below the EMA6; 0.0 the conflict rules 6610..6611 (the recorded signal is the day''s gap reading and every fire sits beyond it); the gap rules'' fires sit UNDER theirs, the deacceleration rule''s and every no-action rule''s BEYOND theirs) — denormalized from rule_params (no_jump: the 2-year audit''s bar — the next jump day within 5 traded rows at least twice as often as on the other days).';
COMMENT ON COLUMN analysis_signals.custom_signals.cutoff_date      IS 'The qualifying stretch''s FIRST day (the rule''s cutoff date): open_close_gap — the most recent ≥5-traded-day window ending at the trigger day whose down/up-semantics share ≥ 0.60, maximally extended backward (capped at 60 days); the EMA6 rules — the first day of the ≥5-day consistent EMA6-slope run ending the day BEFORE the trigger (ema6_slope_deacceleration: the first day of its ≥2-day above/below-average run — since the 2026-12-13 rule study possibly wrapping one skipped day: the stretch''s span; no_jump: the PREVIOUS jump day of the code — its first jump day carries its own date; the one-sided jump-day rules 6605..6608 read the same previous jump day; no_panic_sell: the code''s previous day in the panic state — itself at the first; the conflict rules 6610..6611: the code''s previous CONFLICT day — itself at the first).';
COMMENT ON COLUMN analysis_signals.custom_signals.stretch_days     IS 'The stretch window''s traded-day length (cutoff_date..date inclusive; ≥ 5 — ema6_slope_deacceleration: ≥ 2; no_jump: the traded rows from the previous jump day to this one, inclusive; no_panic_sell: the traded rows from the code''s previous day in the panic state).';
COMMENT ON COLUMN analysis_signals.custom_signals.side_share       IS 'The stretch''s qualifying-day share: open_close_gap — the down (buy) / up (sell) directional-gap-day share (≥ 0.60, the share of window days with a DOWN move > 0.6σ on either gauge / an UP move > 0.6σ); ema6_slope_gap — 1.0 (consistent by construction: every day of the stretch carries the same EMA6-slope sign); ema6_slope_deacceleration — the above/below-average-day share of its stretch (1.0 on an unbroken run; below it when the 2026-12-13 one-skip tolerance wrapped a paused day); no_jump: the jump-day share of the spacing window — 2 / stretch_days, 1.0 at a first jump; the one-sided no-action rules: the same marked-day share of their spacing window).';
COMMENT ON COLUMN analysis_signals.custom_signals.confidence       IS 'The fire''s CONFIDENCE in integer basis points (the history_signals scale; 10000 = 100%). Since the 2026-12-12 confidence tiers (the MFE20 basis since 2026-12-13): the MEASURED MFE20 of the fire''s strength tier — the tier''s mean max favorable excursion within 20 traded rows x 100 (the move the setup typically offers; the ladders were re-measured 2026-12-13 on the rule study''s populations) on the row''s own sec_type (config.CONF_BP): ema6_slope_deacceleration BUY = the 5-day EMA6 drop band (mild 2..4% / deep 4..6% / crash 6+%) x the turn''s strength (partial / full — the day''s slope change against the stretch below / at least the stretch''s own mean slope); its SELL = the ordered ladder established rollover < partial turn < young climb full turn < steep-spike full turn; the two gap rules = the stretch length (5 | 6-10 | 11-15 | 16+ days). The signal tier''s two clamps apply: [0, 10000] on the positive side; NEGATIVE (the reject tier — NO BUY / NO SELL, never the inverse action) only below the -200bp reject bar (REJECT_DIR_AVE_MAX -2.0%), the silent band between records 0 = unproven, never rejected — no measured tier reaches the bar. Each tier''s name, condition, measured bp, signed forward-blend edge (the measured record) and recorded confidence ride the rule row''s rule_params.confidence. no_jump (6604): every fire records the FIXED NEGATIVE confidence -150bp on both sides — NO BUY / NO SELL, the no-action marker (a severity hint, not a measured edge; the -200bp reject-bar clamp governs measured tiers only). The one-sided no-action rules (6605..6609) record the same fixed -150bp on their one declined side, as do the conflict rules (6610..6611).';
