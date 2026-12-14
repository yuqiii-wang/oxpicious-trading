/**
 * Constants of the Composites "Macro" page (/analysis/composites/macro) —
 * the US / global → CN macro transmission analytics of the 2026-12-05
 * macro regions study (analysis.macro_analytics → the analysis.macro_*
 * tables).
 */
import type {
  MacroChannelExposure,
  MacroMarketDailyRow,
  MacroMarketRegimeRow,
  MacroOvernightPassthroughRow,
  MacroStateRow,
} from "@shared/types";

/** The API prefix the page's Refresh drops (every /macro/* reader). */
export const MACRO_ANALYTICS_API_PREFIX = "/api/analysis/macro/";

/** The per-index rolling pass-through's RESPONSES — what the index does
 *  with the overnight S&P 500 move. The first three read the table's
 *  corr_<response>_<window> columns over the picked window; "lead" is the
 *  2s10s curve lead record (its window is the table's fixed 250 rows). */
export const PASSTHROUGH_RESPONSES = [
  { id: "gap", label: "Open gap", note: "corr of the overnight S&P 500 move with the open gap — how much of it the CN open prices" },
  { id: "close", label: "Day return", note: "corr of the overnight S&P 500 move with the full-day return — what survives into the close" },
  { id: "intraday", label: "Intraday", note: "corr of the overnight S&P 500 move with the open→close move — above 0 the priced-in move continues, below 0 it fades" },
  { id: "lead", label: "Curve lead", note: "corr of the US 2s10s change 20 sessions earlier with the 20-session return that followed — above 0 a steepening US curve led the index higher" },
] as const;

export type PassthroughResponse = (typeof PASSTHROUGH_RESPONSES)[number]["id"];

/** The rolling windows, in the index's own rows. */
export const PASSTHROUGH_WINDOWS = [60, 120, 250] as const;

export type PassthroughWindow = (typeof PASSTHROUGH_WINDOWS)[number];

/** The table's numeric columns (the row's date / code are strings). */
export type PassthroughValueCol = Exclude<keyof MacroOvernightPassthroughRow, "date" | "code">;

/** The rolling column of one response over one window (the table's
 *  naming: corr_gap_60, corr_close_250, lead_corr_250, …). */
export function passthroughRollingColumn(
  response: PassthroughResponse,
  window: PassthroughWindow,
): PassthroughValueCol {
  if (response === "lead") return "lead_corr_250";
  return `corr_${response}_${window}` as PassthroughValueCol;
}

/** The expanding (since the index's first row) column of one response. */
export function passthroughExpandingColumn(
  response: PassthroughResponse,
): PassthroughValueCol {
  if (response === "lead") return "exp_lead_corr";
  return `exp_corr_${response}` as PassthroughValueCol;
}

/** The calendar-year-to-date column of one response — null for the
 *  responses the table carries no YTD corr for. */
export function passthroughYtdColumn(
  response: PassthroughResponse,
): PassthroughValueCol | null {
  if (response === "gap" || response === "close") {
    return `ytd_corr_${response}` as PassthroughValueCol;
  }
  return null;
}

/** The half-year REGIME views — which columns of the regime table the
 *  bars chart plots (each a correlation; the optional line rides the
 *  right axis in %). */
export const REGIME_VIEWS = [
  {
    id: "passthrough",
    label: "S&P pass-through",
    note: "median across indices of the half-year corr of the overnight S&P 500 move with the open gap / day return; the line = the share of indices whose day-return corr is positive",
    bars: [
      { col: "spx_corr_gap_median", label: "Open gap corr" },
      { col: "spx_corr_close_median", label: "Day return corr" },
    ],
    line: { col: "spx_corr_close_share_pos", label: "Day-return corr > 0 (share of indices)", axisName: "share > 0 (%)", unit: "share" },
  },
  {
    id: "drivers",
    label: "Other drivers",
    note: "median across indices of the half-year corr of the day return with the other overnight drivers",
    bars: [
      { col: "ixic_corr_close_median", label: "NASDAQ" },
      { col: "dxy_corr_close_median", label: "USD index" },
      { col: "us10_corr_close_median", label: "US 10Y yield" },
      { col: "btc_corr_close_median", label: "Bitcoin" },
    ],
    line: null,
  },
  {
    id: "rates",
    label: "Rates & see-saw",
    note: "the half-year corr of the CGB 10Y daily change with the US 10Y overnight change (the rates pass-through) and of the index day return with the CGB 10Y change (the stock-bond see-saw); the line = the mean CN-US 10Y spread (pp)",
    bars: [
      { col: "us10_to_cn10_corr", label: "US 10Y → CGB 10Y corr" },
      { col: "cn_seesaw_corr_median", label: "Stock-bond see-saw corr" },
    ],
    line: { col: "cn_us_spread_10y_mean_pp", label: "CGB − UST 10Y (pp)", axisName: "spread (pp)", unit: "pp" },
  },
  {
    id: "comovement",
    label: "US / global co-movements",
    note: "the half-year mean of the 60-session rolling corr of the two daily changes",
    bars: [
      { col: "us_spx_us10y_corr", label: "S&P 500 vs US 10Y" },
      { col: "gc_us10y_corr", label: "Gold vs US 10Y" },
      { col: "gc_dxy_corr", label: "Gold vs USD index" },
      { col: "btc_ixic_corr", label: "Bitcoin vs NASDAQ" },
    ],
    line: null,
  },
  {
    id: "lead",
    label: "Curve lead",
    note: "median across indices of the half-year corr of the US 2s10s change 20 sessions earlier with the 20-session return that followed; the line = the share of indices with it positive",
    bars: [{ col: "curve20_lead_corr_median", label: "2s10s lead corr" }],
    line: { col: "curve20_lead_share_pos", label: "Lead corr > 0 (share of indices)", axisName: "share > 0 (%)", unit: "share" },
  },
] as const;

export type RegimeView = (typeof REGIME_VIEWS)[number]["id"];
export type RegimeBarCol = Exclude<keyof MacroMarketRegimeRow, "date" | "end_date">;

/** One view's right-axis line: a share of indices (0..1, drawn in %) or
 *  a spread in percentage points — `label` is its legend entry, `axisName`
 *  the right axis's own (short) name. */
export interface RegimeLineSpec {
  readonly col: RegimeBarCol;
  readonly label: string;
  readonly axisName: string;
  readonly unit: "share" | "pp";
}

/** One view of the regime chart, widened to a plain interface (the
 *  `as const` tuple's literal types are awkward to pass around). */
export interface RegimeViewSpec {
  readonly id: RegimeView;
  readonly label: string;
  readonly note: string;
  readonly bars: ReadonlyArray<{ col: RegimeBarCol; label: string }>;
  readonly line: RegimeLineSpec | null;
}

/** The MARKET DAILY views — which columns of the daily table the market
 *  chart plots. `kind`: "bars" ride the left axis, "bars2" the right
 *  axis, "line" / "line2" are lines on the left / right axis. */
export const MARKET_VIEWS = [
  {
    id: "rates",
    label: "US → CN 10Y",
    note: "the US 10Y overnight change (bp, bars) and the CGB 10Y same-day change (bp, line)",
    series: [
      { col: "us10_overnight_bp", label: "US 10Y overnight (bp)", kind: "bars", color: "us" },
      { col: "cn10_day_bp", label: "CGB 10Y day (bp)", kind: "line", color: "cn" },
    ],
  },
  {
    id: "rates_pt",
    label: "Rates pass-through",
    note: "the rolling corr of the CGB 10Y daily change with the US 10Y overnight change — how much of the US move the CGB repeats the same day",
    series: [
      { col: "pt_corr_120", label: "corr, 120 rows", kind: "line", color: "us" },
      { col: "pt_corr_250", label: "corr, 250 rows", kind: "line", color: "cn" },
    ],
  },
  {
    id: "gold",
    label: "COMEX → SGE gold",
    note: "the COMEX gold overnight move (log %, bars) and the SGE Au99.99 same-day return (log %, line)",
    series: [
      { col: "gc_overnight_pct", label: "COMEX gold overnight (%)", kind: "bars", color: "us" },
      { col: "sge_ret_pct", label: "SGE Au99.99 day (%)", kind: "line", color: "cn" },
    ],
  },
  {
    id: "gold_pt",
    label: "Gold / silver pass-through",
    note: "the rolling 120-row corr of the SGE day return with the COMEX overnight move",
    series: [
      { col: "au_corr_120", label: "Au99.99 vs COMEX gold corr", kind: "line", color: "us" },
      { col: "ag_corr_120", label: "Ag99.99 vs COMEX silver corr", kind: "line", color: "cn" },
    ],
  },
  {
    id: "spread",
    label: "CN-US 10Y spread",
    note: "CGB 10Y − US 10Y (percentage points) at the CN open — the 中美利差",
    series: [{ col: "cn_us_spread_10y", label: "CGB − UST 10Y (pp)", kind: "line", color: "cn" }],
  },
  {
    id: "liquidity",
    label: "Liquidity",
    note: "FDR007 − the 7D OMO rate (bp, bars) and the reverse-repo outstanding balance (stored in yuan, shown in 亿 — ÷1e8, line)",
    series: [
      { col: "fdr007_omo7d_gap_bp", label: "FDR007 − OMO 7D (bp)", kind: "bars", color: "us" },
      { col: "repo_outstanding", label: "Reverse-repo outstanding (亿)", kind: "line2", color: "cn", displayScale: 1e-8 },
    ],
  },
] as const;

export type MarketView = (typeof MARKET_VIEWS)[number]["id"];
export type MarketSeriesKind = "bars" | "line" | "bars2" | "line2";
export type MarketSeriesColor = "us" | "cn";

/** One plotted series of a market daily view. */
export interface MarketSeriesSpec {
  readonly col: Exclude<keyof MacroMarketDailyRow, "date">;
  readonly label: string;
  readonly kind: MarketSeriesKind;
  readonly color: MarketSeriesColor;
  /** Display multiplier applied to the stored value (stored yuan → 亿
   *  shown = 1e-8). Absent = plot the stored value as-is. */
  readonly displayScale?: number;
}

export interface MarketViewSpec {
  readonly id: MarketView;
  readonly label: string;
  readonly note: string;
  readonly series: ReadonlyArray<MarketSeriesSpec>;
}

/** The eight RIGHT-CLOSED bands of the overnight S&P 500 move, in the
 *  table's order (bucket_no 0..7). */
export const SPX_BUCKET_LABELS = [
  "≤ −2%", "(−2, −1]", "(−1, −0.5]", "(−0.5, 0]",
  "(0, 0.5]", "(0.5, 1]", "(1, 2]", "> 2%",
] as const;

/** A correlation with its sign (three decimals; "—" when null). */
export function fmtCorr(v: unknown): string {
  const n = Number(v);
  return v == null || !Number.isFinite(n) ? "—" : (n >= 0 ? "+" : "−") + Math.abs(n).toFixed(3);
}

/** A log-% / bp value with its sign (two decimals; "—" when null). */
export function fmtSigned(v: unknown, digits = 2): string {
  const n = Number(v);
  return v == null || !Number.isFinite(n) ? "—" : (n >= 0 ? "+" : "−") + Math.abs(n).toFixed(digits);
}

/** The half-year label of a regime row — its key date's year + H1/H2. */
export function halfYearLabel(date: string): string {
  const year = date.slice(0, 4);
  const month = Number(date.slice(5, 7));
  return `${year} H${month > 6 ? 2 : 1}`;
}

// ---------------------------------------------------------------------------
// The transmission logic of the 2026-12-05 impact study (the guide's
// section 8): the channel / state vocabularies behind the per-index card.
// ---------------------------------------------------------------------------

export type ChannelDriver = MacroChannelExposure["driver"];

/** The overnight CHANNELS (外盘传导渠道) — the API's driver keys and their
 *  labels (the US 10Y move is in bp, the rest log %). */
export const CHANNEL_LABELS: Record<ChannelDriver, string> = {
  spx: "S&P 500",
  ixic: "NASDAQ",
  dxy: "USD index",
  us10: "US 10Y",
  gc: "COMEX gold",
  btc: "Bitcoin",
};

export type StateDimension = MacroStateRow["dimension"];

/** The CN-side states (外盘传导的状态依赖) — each KNOWN AT THE OPEN of the
 *  session — in the API's display order, with their labels. */
export const STATE_DIMENSIONS: ReadonlyArray<{
  readonly id: StateDimension;
  readonly label: string;
  readonly note: string;
  readonly states: ReadonlyArray<{ readonly key: string; readonly label: string }>;
}> = [
  {
    id: "trend",
    label: "Trend",
    note: "the previous close against its 20-session mean",
    states: [
      { key: "below_ma20", label: "below MA20" },
      { key: "above_ma20", label: "above MA20" },
    ],
  },
  {
    id: "run20",
    label: "20-session run",
    note: "the previous 20 sessions' return",
    states: [
      { key: "down", label: "down > 3%" },
      { key: "flat", label: "flat" },
      { key: "up", label: "up > 3%" },
    ],
  },
  {
    id: "turnover",
    label: "Turnover",
    note: "the previous session's trading amount against its 20-session mean",
    states: [
      { key: "low", label: "缩量 < 0.8×" },
      { key: "normal", label: "normal" },
      { key: "high", label: "放量 > 1.2×" },
    ],
  },
  {
    id: "volatility",
    label: "Volatility",
    note: "the tercile of the previous 20 sessions' return stdev",
    states: [
      { key: "calm", label: "calm" },
      { key: "mid", label: "mid" },
      { key: "volatile", label: "volatile" },
    ],
  },
];

/** A rate (0..1) in percent. */
export function fmtRate(v: unknown, digits = 0): string {
  const n = Number(v);
  return v == null || !Number.isFinite(n) ? "—" : `${(n * 100).toFixed(digits)}%`;
}
