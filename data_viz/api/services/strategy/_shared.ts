/**
 * Shared internals for the strategy service sub-package — SQL constants,
 * DB row types, and row→API mappers used by more than one module.
 *
 * Public API surface is re-exported from ./index.ts.
 */
import { formatDate, toNum } from "../infra/db.service.js";
import type { StrategyDailyRow } from "../../../shared/types.js";

// Algo default — must match the Python DEFAULT_ALGO in
// strategy/factors_and_algos/_algo/registry.py.
// The DB strategy_name is EITHER an algo name (binary mode:
// "macd") OR a portfolio name (mixed mode: "portfolio:bb+macd").
// Default: macd (binary).
export const DEFAULT_STRATEGY_NAME = "macd";

// Fault tolerance pinned to 10% (2026-11-17, user-directed) — must match
// DEFAULT_FAULT_TOLERANCE in strategy/_trading/constants.py. The UI no
// longer varies it; the param stays on the POST /run query for API
// compatibility.
export const DEFAULT_FAULT_TOLERANCE = 10;

// The SOLO modes' own trainers — the TS mirror of SOLO_ALGOS in
// strategy/factors_and_algos/_algo/registry.py (algo name → the Python
// module that trains it). A solo mode is never blended with a signal
// family and is never trained by the kernel trainer: Train Model routes
// a solo selection to its own trainer. Every other selection (the signal
// families) goes to the kernel trainer.
export const SOLO_TRAINERS: Readonly<Record<string, string>> = {
  oracle: "strategy.factors_and_algos._oracle.train",
};

/** The oracle's own 0-100 confidence on every decision of a run — set
 *  when the run replays one of the oracle's SWING models, whose engine
 *  confidence is not a confidence: the compounding account sizes a BUY
 *  as the whole current wealth (qty = the all-in quantity, above 100 as
 *  the account grows) and exits fully; the positive fixed lots fire at
 *  full size. Read off the run's stored config
 *  (strategy/factors_and_algos/_oracle/config.py — the trained
 *  `oracle_model` block, else the flat keys). null on every other run:
 *  a signal family's BUY confidence IS its qty, and so is the oracle's
 *  fixed-lot grade curve (and every oracle run recorded before
 *  2026-12-15, which carries no sizing key). */
export function swingModelConfidence(
  params: Record<string, unknown> | null,
): number | null {
  if (!params) return null;
  const block = params.oracle_model;
  const model = block && typeof block === "object"
    ? (block as Record<string, unknown>)
    : params;
  if (model.sizing === "wealth") return 100;
  if (model.sizing === "units" && model.swings === "positive") return 100;
  return null;
}

// ---------------------------------------------------------------------------
//  DB row types
// ---------------------------------------------------------------------------
export interface TradeDecisionRow {
  decision_no: number;
  side: string;
  exec_date: string | null;
  qty: string | number;
  fill_price: string | number | null;
  normalized_fill_price: string | number | null;
  normalized_mean_buy_price: string | number | null;
  position_before: string | number;
  position_after: string | number;
  cash_before: string | number;
  cash_after: string | number;
  total_qty_before: string | number;
  total_qty_after: string | number;
  realized_pnl: string | number;
  slippage: string | number | null;
  fee: string | number | null;
  signal_value: string | number | null;
  signal_reason: string | null;
  ft_stressed_conf_up: string | number | null;
  ft_stressed_conf_down: string | number | null;
}

export interface SeqRow {
  seq_id: number;
  seq_no: number;
  fault_tolerance: string | number | null;
  /** JSON string (no pg codec) — the run's stored config. */
  params: unknown;
  /** The run's own identity name (binary algo or "portfolio:a+b[_ftN]") —
   *  the signal-marks derivation parses the DISPLAYED run's families off
   *  it, not the request's default name. */
  strategy_name: string;
}

export interface InfoRow {
  first_buy_date: string | null;
  first_buy_fill_price: string | number | null;
  total_realized_pnl: string | number;
  total_abs_pnl: string | number;
  n_sells: number;
  n_buys: number;
}

export interface DailyRow {
  trade_date: string | Date;
  unrealized_pnl: string | number;
  total_pnl: string | number;
  realized_pnl_cum: string | number;
  total_qty: string | number;
  position_value: string | number;
  normalized_mean_buy_period: string | number;
  return_rate: string | number;
  sharpe_ratio: string | number;
  sharpe_ratio_252d: string | number;
  sharpe_ratio_504d: string | number;
}

// ---------------------------------------------------------------------------
//  SQL — the backtest reads (latest strategy_seq, run results, trade
//  decisions, daily state) live in the sql views
//  strategy/_shared/{seq,info,decisions,daily},
//  rendered by services/strategy/backtest.ts via querySqlView.
//  Latest-run priority: 1. is_active = TRUE (strategy_identity) — the run
//  the UI loads by default; 2. seq_no DESC fallback — highest sequence.
//  strategy_name = the ft-suffixed run identity (algo name + "_ft{N}",
//  binary mode) or "portfolio:bb+macd_ft{N}" (mixed mode).
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
//  Mappers
// ---------------------------------------------------------------------------
export function mapDecision(
  r: TradeDecisionRow,
  /** The model's own 0-100 confidence when the run's engine confidence
   *  is a quantity (the oracle's swing models — see swingModelConfidence);
   *  null leaves it unset. */
  confidence: number | null = null,
): import("./backtest.js").StrategyDecision {
  return {
    decision_no: r.decision_no,
    side: r.side as "BUY" | "SELL",
    exec_date: formatDate(r.exec_date),
    qty: toNum(r.qty) ?? 0,
    // only a swing-model run carries the key — every other run's
    // payload stays byte-identical
    ...(confidence !== null ? { confidence } : {}),
    fill_price: toNum(r.fill_price) ?? 0,
    normalized_fill_price: toNum(r.normalized_fill_price) ?? 0,
    normalized_mean_buy_price: toNum(r.normalized_mean_buy_price) ?? 0,
    position_before: toNum(r.position_before) ?? 0,
    position_after: toNum(r.position_after) ?? 0,
    cash_before: toNum(r.cash_before) ?? 0,
    cash_after: toNum(r.cash_after) ?? 0,
    total_qty_before: toNum(r.total_qty_before) ?? 0,
    total_qty_after: toNum(r.total_qty_after) ?? 0,
    realized_pnl: toNum(r.realized_pnl) ?? 0,
    slippage: toNum(r.slippage),
    fee: toNum(r.fee),
    signal_value: toNum(r.signal_value),
    signal_reason: r.signal_reason ?? "",
    ft_stressed_conf_up: r.ft_stressed_conf_up !== null && r.ft_stressed_conf_up !== undefined
      ? toNum(r.ft_stressed_conf_up) : null,
    ft_stressed_conf_down: r.ft_stressed_conf_down !== null && r.ft_stressed_conf_down !== undefined
      ? toNum(r.ft_stressed_conf_down) : null,
  };
}

export function mapDaily(r: DailyRow): StrategyDailyRow {
  return {
    trade_date: formatDate(r.trade_date),
    unrealized_pnl: toNum(r.unrealized_pnl) ?? 0,
    total_pnl: toNum(r.total_pnl) ?? 0,
    realized_pnl_cum: toNum(r.realized_pnl_cum) ?? 0,
    total_qty: toNum(r.total_qty) ?? 0,
    position_value: toNum(r.position_value) ?? 0,
    normalized_mean_buy_period: toNum(r.normalized_mean_buy_period) ?? 0,
    return_rate: toNum(r.return_rate) ?? 0,
    sharpe_ratio: toNum(r.sharpe_ratio) ?? 0,
    sharpe_ratio_252d: toNum(r.sharpe_ratio_252d) ?? 0,
    sharpe_ratio_504d: toNum(r.sharpe_ratio_504d) ?? 0,
  };
}
