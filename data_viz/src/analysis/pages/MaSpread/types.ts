/**
 * Shared types for the MA-Spread analysis page sub-modules.
 */
import type {
  MaSpreadSecType,
  MovAveSpreadHighLowStreak,
  MovAveSpreadMomentumDay,
  MovAveSpreadAlignmentDay,
  MovAveSpreadMoneyFlowGroup,
  MovAveSpreadOhlcGapDay,
  MovAveSpreadOhlcRow,
  MovAveSpreadPairSeries,
  MovAveSpreadPriceVsAmtDay,
  MovAveSpreadRoofFloorEstimateRow,
  MovAveSpreadRoofFloorRebound,
  MovAveSpreadRsiRankDay,
  RsiRankPeriod,
  RsiRankPeriodsMeta,
} from "@shared/types";

/** Props for the MaSpreadPanel component. */
export interface PanelProps {
  code: string;
  name: string;
  secType: MaSpreadSecType;
}

/**
 * The pair chart's right-axis overlay, switched by the Amt | Slopes |
 * Curvatures group in the card header: "amt" shows the lowkey
 * trading-amount bars; slope/curv swap them for the DB-stored direct
 * derivative lines of the price and the 5/20-day MA (or 6/20-day EMA
 * while an EMA pair chip is selected). The RSI Trends overlay rides the
 * "amt" slot via its own button row beneath the chart; Slopes/Curvatures
 * keep precedence over it, and a Roof/Floor window's change-since-anchor
 * plot owns the slot while enabled.
 */
export type ChartOverlay = "amt" | "slope" | "curv";

/** On-demand metric groups loaded so far (per code + refresh). */
export interface ExtrasState {
  amtPairs?: MovAveSpreadPairSeries[];
  ohlc?: MovAveSpreadOhlcRow[];
  rfEstimates?: MovAveSpreadRoofFloorEstimateRow[];
  rfRebounds?: MovAveSpreadRoofFloorRebound[];
  highLowStreaks?: MovAveSpreadHighLowStreak[];
  priceVsAmt?: MovAveSpreadPriceVsAmtDay[];
  ohlcGaps?: MovAveSpreadOhlcGapDay[];
  rsiRanks?: MovAveSpreadRsiRankDay[];
  momentum?: MovAveSpreadMomentumDay[];
  alignment?: MovAveSpreadAlignmentDay[];
  /** The money_flow group — the VWAP / MFI / CMF / A-D series + the
   *  per-family availability verdict (the group the Short-Term Movs
   *  signals panel consumes; plumbed here for the panel's own money-flow
   *  section). */
  moneyFlow?: MovAveSpreadMoneyFlowGroup;
  /** The RSI "periods" unit mode's payload — fetched per (pct, fill
   *  order) (both are part of the incremental period count). */
  rsiPeriods?: MovAveSpreadRsiPeriodState;
}

/** The incremental period counter's settled payload + the request key
 *  it answers (pct + the windows' fill order — the ensure fetch-through
 *  and the shade builder compare it before skipping / drawing). */
export interface MovAveSpreadRsiPeriodState {
  key: string;
  pct: number;
  windows: number[];
  periods: RsiRankPeriod[];
  meta: RsiRankPeriodsMeta | null;
}

/** The RSI Trends section's unit mode — what ONE shade unit is:
 *  "dates" = the by-date Top-% rank shading (every qualifying day
 *  counts); "periods" = the incremental period counter (the pct is a
 *  target in PERIOD units against the code's business-day count: the
 *  day threshold widens 5% at a time until ceil(pct/2 × N) rise and as
 *  many drop periods of ≤5 consecutive same-side days have formed —
 *  so a trend that pins the RSI in a tail shades far more than the
 *  date mode). */
export type RsiUnitMode = "dates" | "periods";

/** The panel's single shade slot's families — activating one clears every
 *  other family's picks (trend phases, RSI Top-% pct, High/Low Streaks,
 *  Px-Vol States, Top-10% OHLC Days, Market Regimes). */
export type ShadeGroupKey = "trend" | "rsiPct" | "streaks" | "pxvol" | "gaps" | "regimes";

/** The Top-10% OHLC Days row's independent toggles. */
export interface GapMarksState {
  spike: boolean;
  flush: boolean;
}

/**
 * The panel's ONE synced dataZoom window (percentages 0-100) — the main
 * plot's slider drives it (either chart's pan/zoom feeds back) and both
 * charts' option builders read it. Manual state sync, NOT echarts.connect:
 * a connect group between the plot and the alignment companion chart
 * re-broadcasts the hover's updateAxisPointer across charts and the
 * forwarded pixel-form event lands in the tooltip sync's hideTip branch,
 * killing the companion chart's own tooltip (2026-11-14 probes).
 */
export interface ChartZoomRange {
  start: number;
  end: number;
}

// Re-export the API types for convenience so callers can import everything
// from a single entry point if desired.
export type { MaSpreadSecType } from "@shared/types";
