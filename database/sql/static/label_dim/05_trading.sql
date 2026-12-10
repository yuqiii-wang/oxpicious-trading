-- ============================================================================
--  static.label_dim seed — TRADING vocabularies
--
--  Order/trade intent at the strategy layer. Owning tables:
--  strategy.trade_decision (trade_side) — PENDING: vocabulary
--  registered, the column is STILL TEXT until table + writers convert;
--  strategy.forecast_next_day (forecast_direction);
--  strategy.portfolio_classification / strategy.portfolio_performance
--  (portfolio_mode, portfolio_category).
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

