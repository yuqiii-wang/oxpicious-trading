/**
 * Rise/Fall Asymmetry page constants — the gauge-metric registry, the
 * chart-window options and the state-chip colors.
 *
 * The metric registry drives BOTH the gauge chart (one line per metric +
 * its reference marks) and the tooltip wording; the reference lines
 * encode the write-time classification thresholds
 * (rf_speed_state at 0.85/1.15, rf_relief_state at 0.10/0.30) and the
 * natural balance points (1.0 for the ratios, 0.5 for the variance
 * share, 0 for the skew).
 */
import {
  DOWN_COLOR,
  MA20_COLOR,
  NEUTRAL_FILL,
  UP_COLOR,
} from "@/theme/chart-palette";

export type RiseFallWindowDays = 252 | 504 | 1260;

export const WINDOW_OPTIONS: { label: string; days: RiseFallWindowDays }[] = [
  { label: "1y", days: 252 },
  { label: "2y", days: 504 },
  { label: "5y", days: 1260 },
];

/** One gauge metric the chart can plot — the key matches the
 *  RiseFallDailyRow field. */
export interface GaugeMetricDef {
  key: string;
  label: string;
  /** The metric's balance/reference marks (y values + labels). */
  marks: { y: number; label: string }[];
  /** Fixed y padding for bounded metrics (undefined = auto-scale). */
  yBounds?: [number, number];
  /** One-sentence tooltip: what the metric reads (hover, not on-page). */
  hint: string;
}

export const GAUGE_METRICS: GaugeMetricDef[] = [
  {
    key: "speed_ratio",
    label: "Speed",
    marks: [
      { y: 1, label: "balanced 1.0" },
      { y: 0.85, label: "fall_fast 0.85" },
      { y: 1.15, label: "rise_fast 1.15" },
    ],
    hint:
      "Median rise-leg speed / median |fall-leg speed| (bp/trading day) " +
      "over the legs confirmed in-window. >1 = rises travel faster than " +
      "falls (the A-share sharp-rise / slow-fall shape); <1 = crash-prone.",
  },
  {
    key: "dur_ratio",
    label: "Duration",
    marks: [{ y: 1, label: "balanced 1.0" }],
    hint:
      "Median fall-leg days / median rise-leg days over the window's " +
      "legs. >1 = falls drag longer than rises run.",
  },
  {
    key: "relief_rate",
    label: "Relief rate",
    marks: [],
    hint:
      "Relief moves (>=2% against the leg) per fall leg over the " +
      "window's falls — the multiple-rebound density.",
  },
  {
    key: "retracement_frac",
    label: "Retrace",
    marks: [
      { y: 0.1, label: "one_way 0.10" },
      { y: 0.3, label: "choppy 0.30" },
    ],
    hint:
      "Mean per-fall retracement: relief moves / |fall %| averaged over " +
      "the window's falls. 0 = one-way capitulation declines; high = " +
      "heavy relief rallies sold into (supply overhang).",
  },
  {
    key: "gap_ratio",
    label: "Gap",
    marks: [{ y: 1, label: "balanced 1.0" }],
    hint:
      "Up-gap days / down-gap days over the window (|open vs prev " +
      "close| > 30bp, real-OHL rows only). <1 = down-gaps dominate.",
  },
  {
    key: "var_up_share",
    label: "Var share",
    marks: [{ y: 0.5, label: "symmetric 0.5" }],
    hint:
      "Share of the window's return variance contributed by up days " +
      "(0.5 = symmetric; <0.5 = falls carry the energy).",
  },
  {
    key: "skew",
    label: "Skew",
    marks: [{ y: 0, label: "0" }],
    hint:
      "Fisher-Pearson g1 skew of the window's daily returns. Negative " +
      "= left-tail crash-prone; positive = melt-up right tail.",
  },
];

export const RELIEF_EARLY_HINT =
  "Share of the window's reliefs whose origin sits in the parent " +
  "fall's first half — early-biased relief reads as bottoming-early; " +
  "late relief reads as a clean trend into the pivot.";

export const ONR_HINT =
  "Sum of overnight returns / sum of |daily returns| over the " +
  "window's real-OHL rows ([-1, 1]) — how much of the total move " +
  "happened overnight (the T+1 untradeable leg).";

/** The state chips' colors (semantic, shared tokens). */
export const SPEED_STATE_COLORS: Record<number, string> = {
  0: DOWN_COLOR, // fall_fast — red
  1: NEUTRAL_FILL, // balanced — gray
  2: UP_COLOR, // rise_fast — green
};

export const RELIEF_STATE_COLORS: Record<number, string> = {
  0: UP_COLOR, // one_way — green (clean trend)
  1: MA20_COLOR, // mild_relief — amber
  2: DOWN_COLOR, // choppy — red (supply overhang)
};

export const SPEED_STATE_HINTS: Record<number, string> = {
  0: "fall_fast: the window's falls run sharper than its rises (speed_ratio < 0.85).",
  1: "balanced: rise and fall speeds within the 0.85-1.15 band.",
  2: "rise_fast: sharp rises, slow falls (speed_ratio > 1.15) — the A-share elevator-up / stairs-down shape.",
};

export const RELIEF_STATE_HINTS: Record<number, string> = {
  0: "one_way: falls retrace under 10% — capitulation-style one-way declines.",
  1: "mild_relief: falls retrace 10-30%.",
  2: "choppy: falls retrace over 30% — heavy relief rallies sold into (supply overhang grind).",
};
