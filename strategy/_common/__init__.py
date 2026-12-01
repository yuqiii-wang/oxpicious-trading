"""Internal shared utilities for strategy backtest + risk pipelines.

Anything strategy-agnostic that would be reused by a future strategy
(mean-reversion, momentum, etc.) lives here:

  • constants.py — sec_types, batch size, default buy_notional, basic-stats table map
  • db.py        — async DB connection (re-export of _common.build_commons)
  • fetch.py     — discover available codes in analysis.mov_ave_spreads_detail
                   + fetch trade_decision rows for a (seq_id, code)
  • upsert.py    — strategy_identity + trade_decision upsert (find_seq_id,
                   upsert_strategy_seq, insert_strategy_seq,
                   assign_decision_no, insert_decisions)
  • incremental.py — the incremental missing-date run: per-code verdicts
                   (up_to_date / extend / rebuild / new), the stored-head
                   verification, and the tail writer that extends a live
                   run in place
  • runner.py    — the batched fetch→backtest→upsert loop used by __main__
                   scripts across all sec_types (plan first, compute only
                   the codes that need work, write by verdict)

Strategy-specific signal generation, portfolio engines, and SQL JOINs stay
in their own package (e.g. strategy.singleton_trading).
"""
