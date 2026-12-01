-- SQL write action — strategy.trade_decision tail insert (the incremental
-- extend): the recomputed decisions from the first-divergence date on,
-- written right after the matching tail delete inside one transaction.
-- decision_no is ALREADY assigned by the writer (continuing after the kept
-- head) — no conflict is possible once the tail rows are gone, so this is
-- a plain INSERT (executemany over the run's tail rows).
-- Executed by strategy/_common/incremental.py (TailWriter.extend).
-- Params (asyncpg $n, in order):
--   $1  seq_id                 BIGINT  — the live run
--   $2  decision_no            INTEGER — 1-based ordinal within the seq
--   $3  side                   TEXT    — 'BUY' | 'SELL'
--   $4  qty                    NUMERIC — confidence / sold fraction × book
--   $5  exec_date              DATE    — fill date
--   $6  fill_price             NUMERIC — execution price
--   $7  normalized_fill_price  NUMERIC — fill rebased to 100 at the first BUY
--   $8  normalized_mean_buy_price NUMERIC — cost basis around the decision
--   $9  position_before        NUMERIC — MTM position before
--   $10 position_after         NUMERIC — MTM position after
--   $11 cash_before            NUMERIC — cumulative cash before
--   $12 cash_after             NUMERIC — cumulative cash after
--   $13 total_qty_before       NUMERIC — cumulative qty before
--   $14 total_qty_after        NUMERIC — cumulative qty after
--   $15 realized_pnl           NUMERIC — this SELL's realized P&L
--   $16 slippage               NUMERIC — worst-case fill deviation
--   $17 fee                    NUMERIC — BUY-side fee
--   $18 signal_value           NUMERIC — auxiliary signal magnitude
--   $19 signal_reason          TEXT    — the reason string
--   $20 ft_stressed_conf_up    NUMERIC — FT annotation (NULL = no FT)
--   $21 ft_stressed_conf_down  NUMERIC — FT annotation (NULL = no FT)
INSERT INTO strategy.trade_decision
    (seq_id, decision_no, side, qty, exec_date,
     fill_price, normalized_fill_price, normalized_mean_buy_price,
     position_before, position_after, cash_before, cash_after,
     total_qty_before, total_qty_after, realized_pnl,
     slippage, fee, signal_value, signal_reason,
     ft_stressed_conf_up, ft_stressed_conf_down)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11,
        $12, $13, $14, $15, $16, $17, $18, $19, $20, $21)
