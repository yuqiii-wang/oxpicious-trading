-- ============================================================================
--  static.label_dim seed — TRADING vocabularies
--
--  Order/trade intent at the strategy layer. Owning tables:
--  strategy.trade_decision (trade_side) — PENDING: vocabulary
--  registered, the column is STILL TEXT until table + writers convert;
--  strategy.forecast_next_day (forecast_direction, kernel_state);
--  strategy.portfolio_classification / strategy.portfolio_performance
--  (portfolio_mode, portfolio_category); strategy.training_trials
--  (training_stage); the market-closure taxonomy of the holiday / weekend
--  study analysis.holiday_events / analysis.holiday_days /
--  analysis.holiday_study_days (holiday_kind, holiday_name, code_scope).
-- ============================================================================

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- trade_side: strategy.trade_decision (PENDING)
    ('trade_side', 0, 'BUY',  0),
    ('trade_side', 1, 'SELL', 1);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- forecast_direction: strategy.forecast_next_day.direction (the ±kσ
    -- next-day scenario's side of the move)
    ('forecast_direction', 0, 'down', 0),
    ('forecast_direction', 1, 'up',   1);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- kernel_state: strategy.forecast_next_day.kernel_state — the kernel
    -- blend's decision state at a forecast bar (the strategy's own
    -- _kernel.data_definitions STATE_* codes, registered here for the
    -- forecast register): the gate did not fire, fired alone, was
    -- AMPLIFIED by an agreeing day-potential history, or NULLIFIED a
    -- disagreeing one.
    ('kernel_state', 0, 'inactive', 0),
    ('kernel_state', 1, 'gate',      1),
    ('kernel_state', 2, 'amplify',   2),
    ('kernel_state', 3, 'nullify',   3);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- portfolio_mode: strategy.portfolio_classification /
    -- strategy.portfolio_performance — which strategy surface's universe
    -- the portfolio rows mirror (1 pairs / 2 multi reserved)
    ('portfolio_mode', 0, 'singleton', 0),
    ('portfolio_mode', 1, 'pairs', 1),
    ('portfolio_mode', 2, 'multi', 2);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- portfolio_category: strategy.portfolio_classification.category — the
    -- Portfolio tab's 4 buckets. 0/1 are the classification-driven debt
    -- split (ChinaBond curve sector RATES|CREDIT + bond-ETF industries);
    -- 2/3 the equity split by the defensive score rule
    -- (strategy/portfolio/config.py)
    ('portfolio_category', 0, 'debt_treasury', 0),
    ('portfolio_category', 1, 'debt_credit', 1),
    ('portfolio_category', 2, 'equity_defensive', 2),
    ('portfolio_category', 3, 'equity_high_vol', 3);


INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- training_stage: strategy.training_trials.stage — WHICH stage of
    -- the kernel trainer's HIERARCHICAL search evaluated a trial
    -- (strategy/factors_and_algos/_kernel/train/search.py). The gate
    -- establishes signal quality first (history off), the history
    -- demonstrates additional value at the frozen gate, and the
    -- confidence scalers — the amplification factor and the today
    -- kernels (the valuation / risk / position scalers that read today
    -- only, 2026-12-13) — are set last by ONE exhaustive grid (scaling,
    -- 2026-12-14). Codes 3 amplify / 4 today are the two separate stages
    -- of runs recorded 2026-12-12..14, before the merge.
    -- NULL = a pre-staged row (the former flat sweep over all
    -- coordinates together).
    ('training_stage', 0, 'baseline', 0),
    ('training_stage', 1, 'gate', 1),
    ('training_stage', 2, 'history', 2),
    ('training_stage', 3, 'amplify', 3),
    ('training_stage', 4, 'today', 4),
    ('training_stage', 5, 'scaling', 5);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- holiday_kind: analysis.holiday_events.kind + analysis.holiday_days
    -- .to_kind / from_kind — the market-closure taxonomy of the holiday /
    -- weekend study (analysis.holiday_study). weekend = the plain Sat-Sun
    -- closure with no closed session; short_holiday = a public-holiday
    -- closure with 1..4 closed sessions; long_holiday = a golden week
    -- (5+ closed sessions — 春节 / 国庆) OR two holiday closures bridged
    -- by fewer than 5 sessions (people take leave to join them into one
    -- long break, user-directed 2026-12-13)
    ('holiday_kind', 0, 'weekend',       0),
    ('holiday_kind', 1, 'short_holiday', 1),
    ('holiday_kind', 2, 'long_holiday',  2);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- holiday_name: analysis.holiday_events.name / name_to + analysis
    -- .holiday_days.to_name / from_name — the festival a public-holiday
    -- closure belongs to, rule-named off its calendar span (the Oct-1 /
    -- Jan-1 / May-1 / Apr-4..6 anchors, the Jan-Feb golden week, a
    -- May-20..Jun closure = dragon_boat, a September one = mid_autumn).
    -- NULL = a weekend closure (no festival) or a closure no rule names
    ('holiday_name', 0, 'new_year',        0),
    ('holiday_name', 1, 'spring_festival', 1),
    ('holiday_name', 2, 'qingming',        2),
    ('holiday_name', 3, 'labour_day',      3),
    ('holiday_name', 4, 'dragon_boat',     4),
    ('holiday_name', 5, 'mid_autumn',      5),
    ('holiday_name', 6, 'national_day',    6);

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- code_scope: analysis.holiday_study_days.scope — WHICH codes of the
    -- sec_type a study row's cross-section aggregates over (the run scope
    -- is a passed argument — _common.code_scope.CodeScope.kind — and the
    -- row records it)
    ('code_scope', 0, 'all',       0),
    ('code_scope', 1, 'important', 1),
    ('code_scope', 2, 'test',      2),
    ('code_scope', 3, 'codes',     3);
