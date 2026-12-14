/**
 * Singleton backtest — reads pre-computed backtest results from the DB.
 *
 * The backtest itself is run by the Python package
 * `strategy.singleton_trading` (python -m strategy.singleton_trading), which
 * writes results to:
 *   - strategy.strategy_identity (pure identity: one row per (strategy, code) run)
 *   - strategy.strategy_results  (1:1 with strategy_identity: run RESULTS — dates,
 *     total_buy_cost, the first-buy normalization anchor, P&L summary)
 *   - strategy.trade_decision (ordered decisions; each carries
 *     normalized_fill_price = fill_price / first_buy_fill_price * 100, so the
 *     first BUY reads as 100 and later fills as % change from entry)
 *
 * This module reads those pre-computed results and pairs them with the
 * OHLC / MA / trading-amount series from the mov-ave-spreads API so the
 * UI can render the chart + B/S markers + decision table. The chart also
 * rebases its OHLC/MA series off strategy_results.first_buy_fill_price so the
 * whole plot is in the same base-100 frame as the markers.
 *
 * If no backtest run exists for the requested (code, sec_type), an empty
 * decisions array is returned (the UI shows an "info" alert).
 */
import { getMovAveSpreadChart } from "../analysis/mov-ave-spreads/index.js";
import { formatDate, toNum } from "../infra/db.service.js";
import { querySqlView } from "@api/lib/sql-views";
import type { StrategyDailyRow, StrategySecType } from "../../../shared/types.js";
import { parseDebtCode } from "./important-stocks.js";
import {
  DEFAULT_STRATEGY_NAME,
  type TradeDecisionRow,
  type SeqRow,
  type InfoRow,
  type DailyRow,
  mapDecision,
  mapDaily,
} from "./_shared.js";

// ---------------------------------------------------------------------------
//  Response types
// ---------------------------------------------------------------------------
export interface StrategyDecision {
  decision_no: number;
  side: "BUY" | "SELL";
  exec_date: string;
  qty: number;
  fill_price: number;
  /** fill_price rebased to 100 at the first BUY fill (= fill_price /
   *  strategy_results.first_buy_fill_price * 100). First BUY = 100; later fills
   *  read as % change from entry (105 = +5%, 94 = -6%). */
  normalized_fill_price: number;
  /** Weighted-avg BUY normalized_fill_price across all historical BUYs still
   *  in the remaining position (cost basis). BUY rows carry the post-BUY
   *  value; SELL rows carry the pre-SELL value used to compute realized_pnl. */
  normalized_mean_buy_price: number;
  position_before: number;
  position_after: number;
  cash_before: number;
  cash_after: number;
  /** Cumulative quantity (in qty/confidence units, NOT /100) before/after
   *  this decision. BUY adds qty (= confidence); SELL subtracts qty_sold
   *  (= (confidence/100) * total_qty_before). */
  total_qty_before: number;
  total_qty_after: number;
  realized_pnl: number;
  /** Slippage = |fill_price - close| / 100: how far the worst-case OHLC fill
   *  deviates from the day's close, normalized to per-100-shares scale.
   *  ≥ 0 for both BUY and SELL. */
  slippage: number | null;
  /** Fee = 0.2% of BUY notional (normalized money). BUY only; 0 for SELL.
   *  Deducted from cash_after on BUY. */
  fee: number | null;
  signal_value: number | null;
  signal_reason: string;
  /** FT stressed confidence when OHLC moved UP. NULL = no FT applied.
   *  0 = trade would be removed under UP stress. >0 = stressed magnitude. */
  ft_stressed_conf_up: number | null;
  /** FT stressed confidence when OHLC moved DOWN. NULL = no FT applied.
   *  0 = trade would be removed under DOWN stress. >0 = stressed magnitude. */
  ft_stressed_conf_down: number | null;
}

export interface StrategyOhlcRow {
  date: string;
  open: number | null;
  close: number | null;
  high: number | null;
  low: number | null;
  trading_amount: number | null;
  ma5: number | null;
  ma60: number | null;
}

export interface StrategyBacktestResponse {
  code: string;
  name: string;
  sec_type: StrategySecType;
  ohlc: StrategyOhlcRow[];
  decisions: StrategyDecision[];
  daily: StrategyDailyRow[];
  summary: {
    n_buys: number;
    n_sells: number;
    realized_pnl: number;
    final_cash: number;
    total_return_pct: number;
    total_buy_cost: number;
    /** exec_date of the FIRST BUY decision — the normalization anchor date
     *  (null if the run made no BUY). */
    first_buy_date: string | null;
    /** fill_price of the FIRST BUY decision — the normalization anchor. The
     *  chart rebases OHLC/MA series off this so the first BUY sits at y=100.
     *  null if no BUY. */
    first_buy_fill_price: number | null;
  };
  /** Fault tolerance percentage (0-20) applied to this run. 0 = baseline. */
  fault_tolerance: number;
  /** The displayed run's strategy_identity.seq_id (null = no run found). */
  seq_id: number | null;
  /** Display counter of the displayed run (null = no run found). */
  seq_no: number | null;
  /** The displayed run's stored config (params JSONB: trading keys + the
   *  comb block + params_version on portfolio runs). null = no run found. */
  params: Record<string, unknown> | null;
}

// JSONB cells arrive as JSON strings (no pg codec registered in this app).
function parseJsonObj(v: unknown): Record<string, unknown> | null {
  if (v === null || v === undefined) return null;
  const parsed = typeof v === "string" ? JSON.parse(v) : v;
  return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
}

// ---------------------------------------------------------------------------
//  Main entry — reads pre-computed backtest from DB + OHLC from mov-ave-spreads
// ---------------------------------------------------------------------------
export async function runSingletonBacktest(
  rawCode: string,
  rawSecType: string | undefined | null,
  strategyName: string = DEFAULT_STRATEGY_NAME,
  /** When given, load THIS run (the run-history selector) instead of the
   *  latest/active one. */
  seqId?: number | null,
): Promise<StrategyBacktestResponse> {
  const secType = (rawSecType as StrategySecType) ?? "index";

  // 1. Fetch underlying chart series:
  //    - equity (index/etf/stock): OHLC + MA from mov-ave-spreads
  //    - debt: ChinaBond yield series (%) from analysis.debt_roof_floor_lines
  let resolvedCode = rawCode;
  let resolvedName = rawCode;
  let ohlc: StrategyOhlcRow[] = [];

  if (secType === "debt") {
    const parsed = parseDebtCode(rawCode);
    if (parsed) {
      const debtRows = await querySqlView<{
        date: string | Date;
        yield_pct: string | number;
        curve_name: string | null;
      }>("strategy/debt/backtest_series", {
        curve: parsed.curve,
        tenor_code: parsed.tenorCode,
      });
      const curveName = debtRows[0]?.curve_name ?? parsed.curve;
      resolvedName = `${curveName} ${parsed.tenor}`;
      ohlc = debtRows.map((r) => {
        const y = toNum(r.yield_pct);
        return {
          date: formatDate(r.date),
          open: y,
          close: y,
          high: y,
          low: y,
          trading_amount: null,
          ma5: null,
          ma60: null,
        };
      });
    }
  } else {
    const chart = await getMovAveSpreadChart(rawCode, secType);
    resolvedCode = chart.code;
    resolvedName = chart.name;
    const pricePair = chart.pairs.find(
      (p) => p.ma_short === 0 && p.ma_long === 60,
    );
    const ma5Pair = chart.pairs.find(
      (p) => p.ma_short === 5 && p.ma_long === 60,
    );
    ohlc = (pricePair?.rows ?? []).map((r, i) => ({
      date: r.date,
      open: r.open ?? null,
      close: r.short_value ?? null,
      high: r.high ?? null,
      low: r.low ?? null,
      trading_amount: r.trading_amount ?? null,
      ma5: ma5Pair?.rows[i]?.short_value ?? null,
      ma60: r.long_value ?? null,
    }));
  }

  // 2. Resolve the displayed run: the seq_id-selected run (run-history
  //    selector) when given, else the latest/active one.
  const seqRows = seqId != null
    ? await querySqlView<SeqRow>(
        "strategy/_shared/seq_by_id", { seq_id: seqId })
    : await querySqlView<SeqRow>(
        "strategy/_shared/seq",
        { sec_type: secType, code: rawCode, strategy_name: strategyName });

  // No backtest run found — return chart-only response with empty decisions.
  if (seqRows.length === 0) {
    return {
      code: resolvedCode,
      name: resolvedName,
      sec_type: secType,
      ohlc,
      decisions: [],
      daily: [],
      summary: {
        n_buys: 0, n_sells: 0, realized_pnl: 0,
        final_cash: 0, total_return_pct: 0, total_buy_cost: 0,
        first_buy_date: null, first_buy_fill_price: null,
      },
      fault_tolerance: 0,
      seq_id: null,
      seq_no: null,
      params: null,
    };
  }

  const { seq_id, seq_no, fault_tolerance: ftRaw, params: paramsRaw } = seqRows[0];
  const faultTolerance = toNum(ftRaw) ?? 0;

  // 3. Fetch the 1:1 strategy_results row (run RESULTS: total_buy_cost, first-
  //    buy normalization anchor, P&L summary). The summary is sourced from
  //    here rather than recomputed from decisions so it stays consistent
  //    with the Python-written values.
  const infoRows = await querySqlView<InfoRow>(
    "strategy/_shared/info", { seq_id });
  const info = infoRows[0];
  const totalBuyCost = toNum(info?.total_buy_cost) ?? 0;
  const firstBuyDate = info?.first_buy_date ? formatDate(info.first_buy_date) : null;
  const firstBuyFillPrice = toNum(info?.first_buy_fill_price);
  const nBuys = info?.n_buys ?? 0;
  const nSells = info?.n_sells ?? 0;
  const realizedPnl = toNum(info?.total_realized_pnl) ?? 0;

  // 4. Fetch trade_decision rows for this seq (seq is per-code, so no code
  //    filter needed).
  const decisionRows = await querySqlView<TradeDecisionRow>(
    "strategy/_shared/decisions", { seq_id });
  const decisions = decisionRows.map(mapDecision);

  // 5. Fetch strategy_daily rows (daily portfolio state with unrealized_pnl).
  const dailyRows = await querySqlView<DailyRow>(
    "strategy/_shared/daily", { seq_id });
  const daily = dailyRows.map(mapDaily);

  // 6. final_cash = cash_after of the last decision (cash starts at 0; goes
  //    negative on BUY = borrowing, comes back on SELL). Can be negative if
  //    the strategy is still invested. Sourced from the last decision row
  //    (not stored on strategy_results).
  const finalCash = decisions.length > 0
    ? decisions[decisions.length - 1].cash_after
    : 0;
  // MTM equity = final_cash + position_value of any open position at the
  // last close. When fully closed (total_qty_after = 0), position_value = 0
  // so equity = final_cash = realized_pnl. When open, equity reflects the
  // unrealized MTM gain/loss — the true portfolio value.
  const lastPositionValue = daily.length > 0
    ? daily[daily.length - 1].position_value
    : 0;
  const finalEquity = finalCash + lastPositionValue;
  // Total Return = MTM equity / total_buy_cost (percentage return on peak
  // capital deployed).
  const totalReturnPct = totalBuyCost > 0
    ? (finalEquity / totalBuyCost) * 100
    : 0;

  return {
    code: resolvedCode,
    name: resolvedName,
    sec_type: secType,
    ohlc,
    decisions,
    daily,
    summary: {
      n_buys: nBuys,
      n_sells: nSells,
      realized_pnl: Math.round(realizedPnl * 100) / 100,
      final_cash: Math.round(finalEquity * 100) / 100,
      total_return_pct: Math.round(totalReturnPct * 100) / 100,
      total_buy_cost: Math.round(totalBuyCost * 100) / 100,
      first_buy_date: firstBuyDate,
      first_buy_fill_price: firstBuyFillPrice,
    },
    fault_tolerance: faultTolerance,
    seq_id,
    seq_no,
    params: parseJsonObj(paramsRaw),
  };
}
