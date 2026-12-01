-- SQL write action — strategy.strategy_daily tail insert (the incremental
-- extend): the recomputed daily portfolio-state rows from the
-- first-divergence date on, written right after the matching tail delete
-- inside one transaction (plain INSERT — the tail rows are gone).
-- Executed by strategy/_common/incremental.py (TailWriter.extend).
-- Params (asyncpg $n, in order):
--   $1  seq_id                     BIGINT  — the live run
--   $2  trade_date                 DATE    — the trading day
--   $3  close_price                NUMERIC — actual close
--   $4  normalized_close           NUMERIC — close rebased to the first BUY
--   $5  total_qty                  NUMERIC — cumulative qty carried in
--   $6  cost_basis_norm            NUMERIC — weighted-avg BUY norm price
--   $7  position_value             NUMERIC — MTM position value
--   $8  cash                       NUMERIC — cumulative cash
--   $9  realized_pnl_cum           NUMERIC — cumulative realized P&L
--   $10 unrealized_pnl             NUMERIC — paper P&L at the close
--   $11 total_pnl                  NUMERIC — realized + paper
--   $12 return_rate                NUMERIC — annualized return on capital
--   $13 sharpe_ratio               NUMERIC — all-history ΔP&L Sharpe
--   $14 sharpe_ratio_252d          NUMERIC — rolling 252-row Sharpe
--   $15 sharpe_ratio_504d          NUMERIC — rolling 504-row Sharpe
--   $16 normalized_mean_buy_period NUMERIC — weighted-avg BUY period (days)
--   $17 is_decision_day            BOOLEAN — a decision executed this day
--   $18 decision_no                INTEGER — the decision's no (NULL = none)
INSERT INTO strategy.strategy_daily
    (seq_id, trade_date, close_price, normalized_close,
     total_qty, cost_basis_norm, position_value, cash,
     realized_pnl_cum, unrealized_pnl, total_pnl, return_rate,
     sharpe_ratio, sharpe_ratio_252d, sharpe_ratio_504d,
     normalized_mean_buy_period, is_decision_day, decision_no)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12,
        $13, $14, $15, $16, $17, $18)
