-- ============================================================================
--  Custom RULES — the Signals Custom page's rule layer, modelled on the
--  signal tier's analysis_signals.signal_rules (rule_entry + a JSON
--  document) but a LEAN tier of its own: fired AS DEFINED.
--  Table: analysis_signals.custom_rules
--    PK: (code, sec_type, signal_type, signal_sub_type, trend,
--         regime_state, action)
--
--  The CUSTOM rules tier (2026-12-10; CELL MIGRATION 2026-12-11,
--  user-directed "migrate to Sub signal Action Valid trend regime Bar
--  Evidence Entry aligned to short term movs", then the same day "in
--  simple, no trend, just all"): a lightweight signal family with
--  its own table pair (this table + custom_signals) and its own
--  module analysis.analysis_signals.custom (the valuation/risks tier
--  shape — NOT a SIGNAL_FAMILY_ENTRIES entry, so the shared
--  signal_rules / history_signals write path is untouched). "Fire as
--  defined" = the rule triggers exactly as specified: NO measured
--  gate / pooled verdict / reject tier SUPPRESSES a fire or a rule
--  row. The rows carry the CELL grammar of the Short-Term Movs rules
--  panel with BOTH context axes stamped the CONSTANT POOLED 4 'all'
--  (trend + regime — the sparse-population convention, the retired
--  options families' shape: the fixed definition measures ONE
--  population per (code, sub_type, action); the fires' own trend
--  rides custom_signals as context only). The rule fires on every
--  qualifying day its definition names regardless of validity; the
--  MEASURED evidence (n / dir_ave_pct / hit_rate over the fixed
--  forward blend) rides rule_params.performance and is INFORMATIONAL
--  — is_valid restates the signal tier's SIDE BAR (buy >= 0.25% /
--  sell >= 0%, config GATE_DIR_AVE_MIN) as the same reading aid the
--  Short-Term Movs panel renders, never a gate.
--
--  signal_type     — static.label_dim 'signal_type' (20 custom): the
--                    CUSTOM rules tier.
--  signal_sub_type — static.label_dim 'signal_sub_type' (6600
--                    open_close_gap, 6601 ema6_slope_gap, 6603
--                    ema6_slope_deacceleration — block 6600+): WHICH
--                    custom rule. One sub type carries BOTH sides —
--                    the action column distinguishes (0 buy / 1 sell;
--                    the bollinger pattern). The turn sub type 6602
--                    ema6_slope_turn was REMOVED 2026-12-12 and 6603
--                    ema6_slope_drop RENAMED
--                    ema6_slope_deacceleration the same day
--                    (user-directed — the drop rule's SELL-ONLY
--                    big-gap exit became the two-sided deacceleration
--                    rule).
--                    6604 no_jump (2026-12-13, user-directed "add a
--                    new family no jump, that is no action of sell nor
--                    buy if close to close has a large gap"): the
--                    NO-ACTION rule — the day whose close-to-close gap
--                    (the CLOSE gauge alone, against the tier's
--                    trailing 2-year σ) reads beyond 4.5σ (behind the
--                    ex-rights guard — a move the board's daily limit
--                    cannot produce is no reading); both of its
--                    rows (buy + sell) carry a NEGATIVE confidence: NO
--                    BUY / NO SELL, never the inverse action.
--                    6605..6609 (2026-12-13, user-directed "study and
--                    add history 5d or more day ema and ohlc and close
--                    to close gap as prior knowledge to make no action
--                    decision ... increase more actions ... implement as
--                    sub signal rules"): the ONE-SIDED no-action rules —
--                    the PRIOR KNOWLEDGE on a jump day (the earlier
--                    days' EMA6 move over the prior 5 rows, the day's
--                    turnover vs its own prior-252-row mean, the ETF
--                    breadth — the share of the universe jumping the
--                    same way) decides the side; each ships its ONE
--                    DECLINED side where that action measured a loss
--                    and leaves the other side free, and no_jump keeps
--                    the direction-neutral remainder: 6605
--                    no_capitulation_sell (NO SELL on the DOWN jump that
--                    reverts), 6606 no_breakout_sell (NO SELL on the UP
--                    jump that continues), 6607 no_climax_buy (NO BUY on
--                    an index up jump on a volume climax), 6608
--                    no_lone_jump_buy (NO BUY on an ETF jump the market
--                    did not join), 6609 no_panic_sell (NO SELL on an
--                    ETF NON-jump day >= 3% below its EMA6 — the usual
--                    rule beyond the jump day).
--                    6610..6611 (2026-12-16, user-directed "investigate
--                    strategy singleton custom no action, there are only
--                    a few no action signals, study more to populate
--                    more no action; ok to add compounding to study
--                    signal combination; study existing no action rules
--                    to understand general purposes of the no action
--                    which should be to avoid buy/sell with already
--                    missed opportunities"): the CONFLICT no-action
--                    rules — the COMPOUNDING CANCEL lens as a mark. On
--                    a day a POSITIVE custom rule fired, an OPPOSITE-
--                    side REGULAR-family signal
--                    (analysis_signals.history_signals, confidence
--                    >= 0) fired the SAME day on the same security;
--                    each ships its ONE declined side at the fixed
--                    NEGATIVE confidence: 6610 no_conflict_buy (NO BUY
--                    on a custom BUY fire the day a regular SELL signal
--                    fired — a top-tail day wearing the reversal's
--                    costume; the rebound is already gone), 6611
--                    no_conflict_sell (NO SELL on a custom SELL fire
--                    the day a regular BUY signal fired — a washout
--                    day; the exit's top is behind it). The marked
--                    cohorts fail their own side's gate everywhere; the
--                    same-side co-fire is the confirmation control
--                    (never a mark).
--  trend           — static.label_dim 'trend' (0 top / 1 bottom /
--                    2 rise / 3 fall / 4 all POOLED / 5 unknown):
--                    CONSTANT 4 'all' (POOLED — user-directed "in
--                    simple, no trend, just all"; kept as a PK member
--                    so the panel renders the same trend axis and a
--                    future split needs no reshape).
--  regime_state    — static.label_dim 'regime' (0 calm / 1 hot /
--                    2 panic / 3 quiet / 4 all): CONSTANT 4 (pooled —
--                    the REGIME_FREE families' stamp; kept as a column
--                    so the panel renders the same regime axis).
--  action          — static.label_dim 'action' (0 buy / 1 sell).
--  sec_type        — static.label_dim 'sec_type' (0 etf / 1 index /
--                    2 stock — equity scopes only; the rule reads
--                    open/close).
--
--  COLUMNS
--    is_valid    BOOLEAN — the per-cell informational GATE READING
--                (the signal tier's side bar restated; NEVER a
--                suppressor — the tier still fires as defined).
--    rule_entry  TEXT — the rule's class name (the signal_rules
--                convention).
--    rule_params JSONB — the CONSTANT rule definition + the CELL's
--                measured evidence + the side's CONFIDENCE ladder
--                (2026-12-12). open_close_gap (6600): {kind,
--                gap_bar, gap_std_window, gap_std_min_periods,
--                displacement_bar, stretch_min_days, stretch_majority,
--                stretch_max_days, close_pos_max + turnover_max +
--                turnover_mean_window + turnover_mean_min_periods (the
--                2026-12-13 trigger-day conditions — the BUY day closes
--                below 80% of its range, the SELL day's turnover stays
--                under 1.35x its trailing 20-row mean), value_unit,
--                condition, confidence
--                {...}, gate {dir_ave_bar, passed}, performance {n,
--                dir_ave_pct, hit_rate, through}}. ema6_slope_gap (6601,
--                as ma5_slope_gap until the 2026-12-12 EMA6 rename):
--                {kind, gap_bar, gap_std_window, gap_std_min_periods,
--                ema_span, slope_stretch_days, close_pos_max +
--                turnover_max + turnover_mean_window +
--                turnover_mean_min_periods (the same 2026-12-13
--                trigger-day conditions), value_unit,
--                condition, confidence {...}, gate {...},
--                performance {...}}.
--                ema6_slope_deacceleration (6603, 2026-12-12 as the
--                SELL-ONLY ema6_slope_drop; renamed + given the BUY
--                mirror the same day): {kind, gap_bar (the BIG bar
--                1.0σ — the fires sit BEYOND it), gap_std_window,
--                gap_std_min_periods, ema_span, ma_kind ('ema' — the
--                read tech_stats ema6 since 2026-12-12),
--                slope_avg_window, slope_avg_min_periods,
--                slope_avg_stretch_days (the >=2-day above/below-
--                average run), min_curv_pct (the curvature guard's
--                noise floor — the day's curvature must have turned
--                AGAINST the stretch by this % of close: negative on
--                the sell side, positive on the buy side),
--                buy_drop_min_pct (the BUY trigger's recent-drop floor —
--                the 5-day EMA6 move must be <= -2%),
--                buy_drop_bands_pct (the BUY ladder's drop bands 4 / 6),
--                sell_young_bar_pct + sell_ext_bar_pct (the SELL's
--                young-climb bar 2% and the EXTENDED-rally bar 4% — the
--                rollover of a >=4% rally does not sell),
--                spike_slope_z (the vertical-spike bar — the stretch's
--                mean slope in the slope's own trailing sigma, the one
--                extended rally that still sells), slope_sig_window +
--                slope_sig_min_periods (that sigma's construction),
--                stretch_slope_max_days (the stretch mean slope reads
--                its last <= 6 days), skip_days (the 2026-12-13 1-skip
--                tolerance — one non-conforming day may sit inside the
--                prev stretch), sell_cc_bar (the SELL's big day must
--                ALSO move beyond 1σ close-to-close), buy_turn_lag (the
--                BUY's turn may sit 1 row before the big day over an
--                UNBROKEN stretch), buy_drop10_min_pct + buy_close_pos_max
--                (the BUY's 10-day EMA6 drop floor 3% and its close
--                below 85% of the day's range),
--                value_unit, condition, confidence {...}, gate {...},
--                performance {...}}.
--                confidence = {kind 'tier_mfe20', value_unit 'bp',
--                reject_bar_bp (-200 — the signal tier's reject bar),
--                cap_bp (10000), factors {the ladder's constants},
--                tiers [{code, name, condition, bp, edge_bp,
--                confidence}]} — one entry per strength tier (the
--                2026-12-12 tiers on the 2026-12-13 MFE20 basis): bp =
--                the tier's MEASURED MFE20 on the row's sec_type (its
--                mean max favorable excursion within 20 traded rows —
--                what the setup typically offers; re-measured
--                2026-12-13 on the rule study's populations), edge_bp =
--                the tier's SIGNED forward-blend edge on the same cells
--                (the measured record — negative = measured against the
--                action; never the recorded confidence), confidence =
--                what its fires record (= bp: an MFE is positive by
--                construction; the 2026-12-12 clamps stay for the
--                contract — negative only below the reject bar, the
--                silent band 0).
--                no_jump (6604, 2026-12-13): {kind, gap_bar (the JUMP
--                bar 4.5σ — the fires sit BEYOND it, the CLOSE gauge
--                alone behind the EX-RIGHTS GUARD: a close-to-close move
--                the board's daily limit cannot produce — a bonus-share
--                ex-date in the unadjusted stock series — is no
--                reading), gap_std_window, gap_std_min_periods,
--                confidence_bp (the fixed NEGATIVE -150 every fire
--                records — not a measured edge), near_days (the proof
--                horizon, 5 traded rows), audit {window_start,
--                window_end, window_years, rarity_max, lift_min,
--                near_days, sweep [{bar, share, near, base}],
--                scopes [{sec_type, jump_days, share, near, base,
--                lift}], horizons [{rows, near, base}], per_year_lift
--                {sec_type: [lift 2020..2026]}, cost_of_acting
--                [{sec_type, direction, n, dir_ave_pct, hit_rate}]} —
--                the 2-year audit that set the bar, condition, gate
--                {near_days, lift_min, min_fires, n, lift, passed} —
--                the rule's OWN premise as the validity reading, and
--                performance {n, dir_ave_pct, hit_rate, through — the
--                cost of acting on the security's jump days; up / down
--                {n, dir_ave_pct, hit_rate} the same split by the
--                jump's direction; near [{days, n, rate, base, lift}];
--                median_days_to_next}. No confidence ladder (the
--                confidence is the fixed negative marker).
--                The ONE-SIDED no-action rules (6605..6609,
--                2026-12-13): {kind, declined (buy / sell — the action
--                advised against), gap_bar (the JUMP bar — the day is a
--                jump day; the panic rule 6609 fires on a NON-jump day),
--                gap_std_window, gap_std_min_periods, confidence_bp (the
--                fixed NEGATIVE -150), value_unit (sigma; the panic rule
--                records the close's distance below its EMA6 in pct
--                against its own bar 3), factors {the line's own bars},
--                condition, study {window_start, window_end,
--                resolution_rule, cells [{sec_type, rule, n, dates,
--                dir_ave_bp, deq_bp, hit_rate, h1_bp, h2_bp,
--                legs_lost}], negatives [...]} — the prior-knowledge
--                study's measured record behind the no-action table,
--                gate {declined, bar_pct, min_fires, n, dir_ave_pct,
--                hit_rate, passed} — the DECLINED action's measured loss
--                as the validity reading, and performance {n,
--                dir_ave_pct, hit_rate, through — what the declined
--                action measured on the security's marked days}. No
--                confidence ladder.
--                The CONFLICT no-action rules (6610..6611, 2026-12-16):
--                the same {kind, declined, gap_bar (0.0 — the recorded
--                signal is the day's gap reading, the larger gauge, and
--                every fire sits beyond it), gap_std_window,
--                gap_std_min_periods (those two document the recorded
--                signal's gauge), confidence_bp (-150), value_unit
--                'sigma', factors {window_rows: 0 — the conflict reads
--                the SAME day}, condition, study (the 2026-12-16
--                conflict study's measured record — the same shape),
--                gate, performance} payload. The regular side comes
--                from analysis_signals.history_signals (confidence
--                >= 0) fetched per run — the custom tier's daily step
--                runs after analysis_signals, so same-day current.
--                Rewritten by the module on every run (current-state,
--                like signal_rules).
--
--  POPULATION: analysis.analysis_signals.custom (the rules step wipes
--  the run's (sec_type[, codes]) scope and re-inserts; all INSERTs in
--  Python per project rule). No other writer.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.custom_rules
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The custom rules of the Signals Custom page — one rule per (security, custom rule sub type, action) with both context axes stamped the constant pooled 'all', its constant definition, the measured evidence of its fired signals and the informational validity reading, fired as defined (validity never suppresses a fire; no_jump: both NO BUY / NO SELL rows of a close-to-close jump day, the rule's own premise as its validity reading; the one-sided no-action rules 6605..6609 — the prior knowledge on a jump day decides the side — ship their one declined side where that action measured a loss, with that loss as the validity reading; the conflict no-action rules 6610..6611 — the compounding cancel: a positive custom fire whose day an opposite-side regular-family signal fired the same day — ship their one declined side at the fixed negative confidence, the same measured-loss reading).
-- tags: custom rule, 自定义规则, custom signal, 自定义信号, open close gap, 开收缺口, gap, 缺口, body, 实体, down stretch, 连跌, up stretch, 连涨, ema6 slope, 六日指数均线, narrow gap, 窄缺口, slope deacceleration, 斜率减速, trend stretch, 趋势段, no jump, 不追大波动, no action, 不操作, next extreme, 下一个极端, no capitulation sell, 不恐慌卖出, no breakout sell, 不卖突破, volume climax, 放量, turnover, 成交额, no lone jump buy, 孤立跳变, breadth, 宽度, no panic sell, 恐慌卖出, signal rules, 信号规则, trend, 趋势, regime, 状态, valid, 有效, pooled, 合并

CREATE TABLE IF NOT EXISTS analysis_signals.custom_rules (
    code             TEXT             NOT NULL,
    sec_type         SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type      SMALLINT         NOT NULL,  -- label code (static.label_dim 'signal_type'): 20=custom
    signal_sub_type  SMALLINT         NOT NULL,  -- label code (static.label_dim 'signal_sub_type'): 6600=open_close_gap 6601=ema6_slope_gap 6603=ema6_slope_deacceleration 6604=no_jump 6605=no_capitulation_sell 6606=no_breakout_sell 6607=no_climax_buy 6608=no_lone_jump_buy 6609=no_panic_sell 6610=no_conflict_buy 6611=no_conflict_sell
    trend            SMALLINT         NOT NULL,  -- label code (static.label_dim 'trend'): 0 top | 1 bottom | 2 rise | 3 fall | 4 all (POOLED) | 5 unknown — CONSTANT 4 'all' (user-directed "in simple, no trend, just all": one population per (code, sub_type, action); the fires' own trend rides custom_signals as context)
    regime_state     SMALLINT         NOT NULL DEFAULT 4,  -- label code (static.label_dim 'regime'): 0 calm / 1 hot / 2 panic / 3 quiet / 4 all — CONSTANT 4 (pooled; the REGIME_FREE families' stamp — the tier is regime-free)
    action           SMALLINT         NOT NULL,  -- label code (static.label_dim 'action'): 0=buy 1=sell

    -- The per-cell informational gate reading (the signal tier's side
    -- bar restated — never a suppressor).
    is_valid         BOOLEAN          NOT NULL DEFAULT false,
    -- The rule's class name (the signal_rules convention).
    rule_entry       TEXT             NOT NULL,
    -- The constant rule definition + the cell's measured evidence.
    rule_params      JSONB            NOT NULL,

    created_at       TIMESTAMP        NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_custom_rules PRIMARY KEY (code, sec_type, signal_type, signal_sub_type, trend, regime_state, action),
    CONSTRAINT chk_custom_rules_sec_type  CHECK (sec_type IN (0, 1, 2)),
    CONSTRAINT chk_custom_rules_signal_type CHECK (signal_type = 20),
    CONSTRAINT chk_custom_rules_trend     CHECK (trend BETWEEN 0 AND 5),  -- 5 = unknown (the trend classifier's unclaimed bucket)
    CONSTRAINT chk_custom_rules_regime    CHECK (regime_state BETWEEN 0 AND 4),  -- 4 = all (POOLED — this tier's constant)
    CONSTRAINT chk_custom_rules_action    CHECK (action IN (0, 1))
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_signals', 'custom_rules', 16);

COMMENT ON TABLE  analysis_signals.custom_rules IS 'The rule layer of the Analysis Signals Custom page (2026-12-10; cell migration 2026-12-11, user-directed "in simple, no trend, just all" the same day), modelled on analysis_signals.signal_rules (rule_entry + a JSON document) but a lean tier of its own: one rule per (code, sec_type, signal_type, signal_sub_type, action) with BOTH context axes stamped the CONSTANT POOLED 4 ''all'' (trend + regime — the sparse-population convention; the fixed definition measures one population per side; the fires'' own trend rides custom_signals as context). FIRED AS DEFINED: no gate suppresses a fire or a row; the measured evidence (n / dir_ave_pct / hit_rate over the fixed forward blend) rides rule_params.performance and is informational, and is_valid restates the signal tier''s side bar (buy >= 0.25% / sell >= 0%) as the Short-Term Movs panel''s reading aid, never a gate (the no_jump rule 6604 — 2026-12-13, the NO-ACTION rule whose every fire is a NO BUY / NO SELL pair at a fixed negative confidence — carries its OWN premise as that reading: the next jump within 5 traded rows at least 2x as often as on the security''s other days; the ONE-SIDED no-action rules 6605..6609 — the same day''s prior-knowledge study: the earlier days'' EMA6 move, the day''s turnover vs its own normal and the ETF breadth decide the side of a jump day, each rule shipping its ONE declined side where that action measured a loss — and the CONFLICT no-action rules 6610..6611 — 2026-12-16, the compounding cancel: a positive custom fire whose day an OPPOSITE-side regular-family signal (analysis_signals.history_signals, confidence >= 0) fired the same day, the marked cohorts failing their own side''s gate everywhere — carry that measured loss as the reading: the declined action''s dir_ave_pct below 0 over >= 10 measured marked days). Written and rewritten by analysis.analysis_signals.custom on every run (current-state, wipe scope + insert like signal_rules). The tier''s events live in analysis_signals.custom_signals.';
COMMENT ON COLUMN analysis_signals.custom_rules.code            IS 'The security code in its STORED form (bare for index / etf, exchange-suffixed for stock) — the exact custom_signals key.';
COMMENT ON COLUMN analysis_signals.custom_rules.sec_type        IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock (equity scopes only — the rule reads open/close).';
COMMENT ON COLUMN analysis_signals.custom_rules.signal_type     IS 'The SIGNAL TYPE as its static.label_dim (''signal_type'' domain) SMALLINT code: 20 = custom (the CUSTOM rules tier).';
COMMENT ON COLUMN analysis_signals.custom_rules.signal_sub_type IS 'The SIGNAL SUB TYPE as its static.label_dim (''signal_sub_type'' domain) SMALLINT code — WHICH custom rule: 6600 = open_close_gap, 6601 = ema6_slope_gap, 6603 = ema6_slope_deacceleration (block 6600+; the turn sub type 6602 ema6_slope_turn was REMOVED 2026-12-12 and 6603 ema6_slope_drop RENAMED the same day, user-directed; 6604 = no_jump, 2026-12-13 — the NO-ACTION rule; 6605..6609 = the ONE-SIDED no-action rules, the same day: no_capitulation_sell (NO SELL on the DOWN jump that reverts), no_breakout_sell (NO SELL on the UP jump that continues), no_climax_buy (NO BUY on an index up jump on a volume climax), no_lone_jump_buy (NO BUY on an ETF jump the market did not join), no_panic_sell (NO SELL on an ETF non-jump day >= 3% below its EMA6); 6610..6611 = the CONFLICT no-action rules, 2026-12-16 — the compounding cancel: no_conflict_buy (NO BUY on a custom BUY fire the day a regular-family SELL signal fired), no_conflict_sell (NO SELL on a custom SELL fire the day a regular-family BUY signal fired)). The gap / EMA6 rules and no_jump carry BOTH sides; a one-sided no-action rule ships its DECLINED side only.';
COMMENT ON COLUMN analysis_signals.custom_rules.trend           IS 'The TREND axis as its static.label_dim (''trend'' domain) SMALLINT code — CONSTANT 4 ''all'' (POOLED; user-directed "in simple, no trend, just all"): the fixed definition measures ONE population per (code, sub_type, action), nothing varies by trend; the fires'' own trend state rides custom_signals.trend as context. Kept as a PK member so the panel renders the same trend axis and a future split needs no reshape.';
COMMENT ON COLUMN analysis_signals.custom_rules.regime_state    IS 'The CELL''s market regime as its static.label_dim (''regime'' domain) SMALLINT code: 0 = calm, 1 = hot, 2 = panic, 3 = quiet, 4 = all — CONSTANT 4 (POOLED): the tier is regime-free (a fixed-definition bar, nothing varies by regime); the column exists so the rules panel renders the same regime axis as the signal tier.';
COMMENT ON COLUMN analysis_signals.custom_rules.action          IS 'The ACTION as its static.label_dim (''action'' domain) SMALLINT code: 0 = buy, 1 = sell — the stretch each side fades is the rule''s own (open_close_gap: buy after the down-gap stretch / sell after the up-gap stretch, exit timing; ema6_slope_gap: sell the narrow-gap day after a consistent rising-EMA6-slope stretch / buy after a falling-EMA6 stretch; ema6_slope_deacceleration: SELL the big-gap day after a >=2-day above-average-EMA6-slope stretch, on the real rollover (the curvature — the slope''s one-row change — turned negative beyond the noise floor) / BUY the big-gap day after a below-average stretch on the curvature turning positive (the decline''s deacceleration — the 2026-12-12 user-directed mirror of the sell side; no_jump: both rows are DECLINED — the buy row is NO BUY and the sell row NO SELL, the same advice against the action on a close-to-close jump day; the one-sided no-action rules 6605..6609 ship ONE declined row each — no_capitulation_sell / no_breakout_sell / no_panic_sell a NO SELL row, no_climax_buy / no_lone_jump_buy a NO BUY row — on the days the prior knowledge resolved, no_jump keeping the direction-neutral remainder; the conflict no-action rules 6610..6611 ship ONE declined row each — no_conflict_buy a NO BUY row (the day a regular-family SELL signal fired on a custom BUY fire), no_conflict_sell a NO SELL row (the day a regular-family BUY signal fired on a custom SELL fire)).';
COMMENT ON COLUMN analysis_signals.custom_rules.is_valid        IS 'The per-cell INFORMATIONAL gate reading (2026-12-11): TRUE iff the cell''s own dir_ave_pct cleared its side''s bar — buy >= 0.25% / sell >= 0% (the signal tier''s GATE_DIR_AVE_MIN restated; the digest also rides rule_params.gate). NEVER a suppressor: the tier still fires as defined and every cell ships its row — FALSE only renders as the panel''s "—". The no_jump rule''s (6604) reading is its OWN premise instead of the side bar: TRUE iff the security''s jump days show the next jump within 5 traded rows at least 2x as often as its other days (>= 10 jump days; rule_params.gate). The one-sided no-action rules'' (6605..6611) reading is the no-action tier''s own: TRUE iff the DECLINED action''s dir_ave_pct on the security''s marked days sits below 0 over >= 10 measured days (rule_params.gate).';
COMMENT ON COLUMN analysis_signals.custom_rules.rule_entry      IS 'The rule''s class name (the signal_rules convention): OpenCloseGapRule (6600) | Ema6SlopeGapRule (6601) | Ema6SlopeDeaccelerationRule (6603) | NoJumpRule (6604) | NoCapitulationSellRule (6605) | NoBreakoutSellRule (6606) | NoClimaxBuyRule (6607) | NoLoneJumpBuyRule (6608) | NoPanicSellRule (6609) | NoConflictBuyRule (6610) | NoConflictSellRule (6611).';
COMMENT ON COLUMN analysis_signals.custom_rules.rule_params     IS 'The CONSTANT rule definition + the measured evidence (JSON; the keys are the rule''s own — open_close_gap 6600: kind, gap_bar (THE day bar in σ units — a stretch day is a directional-gap day beyond it, the trigger day''s gap sits below it), gap_std_window, gap_std_min_periods (both gauges'' trailing std construction, shifted 1), displacement_bar, displacement_alt_bar + displacement_alt_days (the stretch''s two-alternative displacement test), stretch_min_days, stretch_majority, stretch_max_days, close_pos_max + turnover_max + turnover_mean_window + turnover_mean_min_periods (the 2026-12-13 trigger-day conditions — the episode''s first quiet day decides: the BUY day closes below 80% of its range, the SELL day''s turnover stays under 1.35x its trailing 20-row mean; a failing day emits nothing), value_unit (sigma), condition (the plain-language trigger sentence), gate {dir_ave_bar, passed}, performance {n, dir_ave_pct, hit_rate, through}; ema6_slope_gap 6601: kind, gap_bar (the NARROW bar 0.4σ), gap_std_window, gap_std_min_periods, ema_span (the EMA span — ma_kind ''ema''; the EMA6 itself is the PRECOMPUTED stats.*_tech_stats.ema6 READ per the macd value-source precedent since 2026-12-12, span 6, was an SMA5 at the first build and an in-engine EMA5 for one day), slope_stretch_days, close_pos_max + turnover_max + turnover_mean_window + turnover_mean_min_periods (the same 2026-12-13 trigger-day conditions), value_unit, condition, confidence, gate, performance; ema6_slope_deacceleration 6603 (2026-12-12 as the SELL-ONLY ema6_slope_drop; renamed + given the BUY mirror the same day, user-directed): kind, gap_bar (the BIG bar 1.0σ — the fires sit BEYOND it, excess positive), gap_std_window, gap_std_min_periods, ema_span (the EMA span — ma_kind ''ema''; the read tech_stats ema6), slope_avg_window + slope_avg_min_periods (the slope''s own trailing mean — the above/below-average bar, shifted 1), slope_avg_stretch_days (the >=2-day above-average climb for the sell side / below-average decline for the buy side, ending the day BEFORE the trigger), min_curv_pct (the curvature guard''s noise floor — the trigger day''s curvature, the slope''s own one-row change, must have turned AGAINST the stretch by this % of close: NEGATIVE on the sell side — a real rollover, not accelerating or almost-unchanged — POSITIVE on the buy side — the decline''s deacceleration), buy_drop_min_pct + buy_drop_bands_pct (the 2026-12-12 BUY trigger adjustment — the 5-day EMA6 move <= -2% — and the ladder''s drop bands 4 / 6), sell_young_bar_pct + sell_ext_bar_pct + spike_slope_z + slope_sig_window + slope_sig_min_periods (the SELL trigger adjustment — the rollover of a >= 4% extended rally does not sell unless the climb is a vertical spike, its stretch''s mean slope >= 2σ of the slope''s own trailing sigma — and the ladder''s young-climb bar 2%), stretch_slope_max_days (the stretch mean slope reads its last <= 6 days), skip_days + sell_cc_bar + buy_turn_lag + buy_drop10_min_pct + buy_close_pos_max (the 2026-12-13 rule study — one non-conforming day may sit inside the prev stretch; the SELL''s big day must ALSO move beyond 1σ close-to-close; the BUY''s turn may sit on the day before the big day over an UNBROKEN stretch, with the 10-day EMA6 move <= -3% and the close below 85% of the day''s range), value_unit, condition, confidence, gate, performance). confidence (every rule but no_jump — the 2026-12-12 tiers on the 2026-12-13 MFE20 basis) = {kind ''tier_mfe20'', value_unit ''bp'', reject_bar_bp -200, cap_bp 10000, factors {the ladder''s constants}, tiers [{code, name, condition, bp, edge_bp, confidence}]} — the side''s CONFIDENCE LADDER: one entry per strength tier, bp = the tier''s MEASURED MFE20 on the row''s sec_type (its mean max favorable excursion within 20 traded rows x 100 — the move the setup typically offers; re-measured 2026-12-13 on the rule study''s populations), edge_bp = the tier''s SIGNED forward-blend edge on the same cells (the measured record — negative = the tier measured against the action; never the recorded confidence), confidence = what its fires record in custom_signals.confidence (= bp: an MFE is positive by construction; the 2026-12-12 clamps stay for the contract — NO BUY / NO SELL only below the reject bar, the silent band between records 0). no_jump (6604, 2026-12-13): kind, gap_bar (the JUMP bar 4.5σ — the fires sit BEYOND it, the CLOSE gauge alone), gap_std_window, gap_std_min_periods, confidence_bp (the fixed NEGATIVE -150 every fire records — not a measured edge), near_days (the proof horizon, 5 traded rows), audit {window_start, window_end, window_years, rarity_max, lift_min, near_days, sweep [{bar, share, near, base}], scopes [{sec_type, jump_days, share, near, base, lift}], horizons [{rows, near, base}], per_year_lift {sec_type: [lift 2020..2026]}, cost_of_acting [{sec_type, direction, n, dir_ave_pct, hit_rate}]} — the 2-year audit that set the bar, condition, gate {near_days, lift_min, min_fires, n, lift, passed} — the rule''s OWN premise as the validity reading, and performance {n, dir_ave_pct, hit_rate, through — the cost of acting on the security''s jump days; up / down {n, dir_ave_pct, hit_rate} the same split by the jump''s direction; near [{days, n, rate, base, lift}]; median_days_to_next}. No confidence ladder — the confidence is the fixed negative marker. The ONE-SIDED no-action rules (6605..6609, 2026-12-13): kind, declined (buy / sell — the action advised against), gap_bar (the JUMP bar — the day is a jump day; the panic rule 6609 fires on a NON-jump day), gap_std_window, gap_std_min_periods, confidence_bp (the fixed NEGATIVE -150), value_unit (sigma; the panic rule records the close''s distance below its EMA6 in pct against its own bar 3), factors {the line''s own bars}, condition, study {window_start, window_end, resolution_rule, cells [{sec_type, rule, n, dates, dir_ave_bp, deq_bp, hit_rate, h1_bp, h2_bp, legs_lost}], negatives [...]} — the prior-knowledge study''s measured record behind the no-action table, gate {declined, bar_pct, min_fires, n, dir_ave_pct, hit_rate, passed} — the DECLINED action''s measured loss as the validity reading, and performance {n, dir_ave_pct, hit_rate, through — what the declined action measured on the security''s marked days}. No confidence ladder.';
COMMENT ON COLUMN analysis_signals.custom_rules.created_at      IS 'Last write (the module''s per-run rewrite).';

CREATE INDEX IF NOT EXISTS idx_custom_rules_family
    ON analysis_signals.custom_rules (sec_type, signal_type);
