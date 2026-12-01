/**
 * The SHORT-TERM SIGNAL RULE view (the Short-Term Tech page's debt
 * curve panel) — one curve's yield against its trailing-year band with
 * the rule's buy/sell events marked through the shared signal-marker
 * layer. The rule's substrate rides the roof/floor lines rows
 * (analysis.debt_roof_floor_lines' period-invariant rule columns —
 * range_pos_252 / in_high_streak / the RSI windows; 2026-12-01 the
 * former stand-alone movements table folded in there and the
 * /debt/short-term-movements endpoints died with the Series history
 * card). One chart — it keeps the dataZoom slider.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonDataZoom, commonGrid, MUTED_PALETTE } from "@/theme/chart-palette";
import {
  STREAK_HIGH_ACCENT_COLOR,
  STREAK_LOW_ACCENT_COLOR,
} from "@/shared/charts/streakBands";
import { signalEventScatterSeries } from "@/shared/charts/signalMarker";
import type { DebtRoofFloorLinesRow } from "@shared/types";

/** The band's lookback (published observations) — the pipeline's
 *  CURVE_RULE_RANGE_WINDOW (the range_pos_252 column name's 252). */
export const RULE_RANGE_WINDOW = 252;

/** The series names — must match the ui.debt.roof-floor docs seed. */
export const YIELD_SERIES_NAME = "Yield";
export const BAND_HIGH_SERIES_NAME = "Trailing-year high";
export const BAND_LOW_SERIES_NAME = "Trailing-year low";

/** Trailing max / min over `RULE_RANGE_WINDOW` observations of the
 *  rows' yields, aligned to the rows (null until the window is full —
 *  the pipeline's min-obs contract). A plain O(n·w) scan over ~1.7k
 *  rows x 252 — cheap, and the identity of the band legs with the
 *  pipeline's stored position is the point. */
function trailingBand(
  yields: number[],
): { high: (number | null)[]; low: (number | null)[] } {
  const w = RULE_RANGE_WINDOW;
  const high: (number | null)[] = new Array(yields.length).fill(null);
  const low: (number | null)[] = new Array(yields.length).fill(null);
  for (let i = w - 1; i < yields.length; i++) {
    let hi = -Infinity;
    let lo = Infinity;
    for (let k = i - w + 1; k <= i; k++) {
      const v = yields[k];
      if (v > hi) hi = v;
      if (v < lo) lo = v;
    }
    high[i] = hi;
    low[i] = lo;
  }
  return { high, low };
}

/** The band's dashed step line (shared by both builders). */
function bandLine(
  name: string,
  data: (number | null)[],
  color: string,
): LineSeriesOption {
  return {
    type: "line",
    name,
    data,
    step: "end",
    symbol: "none",
    lineStyle: { width: 1, type: "dashed", color, opacity: 0.85 },
    emphasis: { disabled: true },
  };
}

// ---------------------------------------------------------------------------
// THE SHORT-TERM SIGNAL RULE state (the debt curve rule)
// ---------------------------------------------------------------------------

/** The rule's legend names — must match the panel's caption. The
 *  no-action classes never emit (the rule has no gate-declined tier). */
export const RULE_BUY_SERIES_NAME = "Rule buy — upper zone / high streak";
export const RULE_SELL_SERIES_NAME = "Rule sell — state end";

/** The rule's zone threshold: a yield at or above this fraction of its
 *  trailing-252-observation range reads as OUT of its year-LOW third
 *  (the upper two-thirds of the range — the axiom's "recently high →
 *  buy" side, mirrored: the no-buy zone IS the Yield Curves card's
 *  zone_low). LOOSENED 2026-11-30 (user-directed "the debt short term
 *  has too few signal"; temp_scripts/
 *  debt_curve_rules_loosen_study_2026-11-30.py): the shipped 2/3 fired
 *  0.9 buy events / yr per series — under even the hedge_pairs 1/yr
 *  floor — while the zone leg carried the rule's whole edge; at 1/3 the
 *  state fires 2.0 / yr at fwd60 +1.55% hit 0.97, positive every year,
 *  worst year +0.86 (the shipped baseline's own worst year). The
 *  band-break high streak leg is unchanged. */
export const RULE_ZONE_THRESHOLD = 1 / 3;

/** One row's rule state — the 2026-11-30 study's combined read, both
 *  legs own-history only (single curve itself, no equity):
 *  `zone` — the yield OUT of its trailing-year LOW third (range_pos_252
 *  at or above the threshold — the upper two-thirds); `streak` — the
 *  session INSIDE a (252, 1) band-break HIGH streak episode (the
 *  strongest measured state: fwd60 +2.00%, hit 0.97, positive every
 *  year). BUY while either is on; the year-LOW third is the no-buy
 *  side — never a short.
 *
 *  THE 2026-12-01 RECHECK (user-directed "base on the new debt analysis,
 *  recheck analysis debt signals and rewrite debt signal rules";
 *  temp_scripts/debt_rule_rooffloor_study_2026-12-01.py) measured the
 *  roof/floor analysis's legs against these triggers on the shipped
 *  bond-image convention: the 252d consensus-roof state is SUBSUMED by
 *  the zone (a yield at its 252d roof sits at the top of its trailing
 *  range by construction — the OR adds zero days, identical 30.1%
 *  occupancy / 2.18 ev/yr), the 60d roof states DILUTE (fwd60 +1.548 →
 *  +1.526, worst year +0.862 → +0.827), and the floor-distance
 *  rewrites + floor vetoes measure within noise or worse — the
 *  TRIGGERS are unchanged. What the recheck DID graduate onto the
 *  surface (through the optional `est` context): the BELOW-FLOOR
 *  EXTREME (the yield at/below its est consensus floor — fwd60 +0.52%
 *  hit 0.79, worst year −0.28: the study's ONLY negative-year state)
 *  as the SELL stance's structural marker, and the ROOF-BREAK gauge
 *  (the yield at/above its PRIOR session's est consensus roof, median
 *  60d — the rf_break roof contract on a yield; the 0→1 entries read
 *  +1.10% fwd60 hit 0.88, n=878) as a second sharpener. Null `est`
 *  keeps both off (the rule reads exactly as before). */
export interface CurveRuleEstContext {
  /** est floor, median method, 252d (yield %) — the same-day read. */
  floorMedian252: number | null;
  /** est roof, median method, 60d (yield %) — the PRIOR session's. */
  roofMedian60Prior: number | null;
}

export function ruleState(
  r: DebtRoofFloorLinesRow,
  est?: CurveRuleEstContext,
): {
  buy: boolean;
  zone: boolean;
  streak: boolean;
  /** The SELL stance's structural extreme: the yield at/below its est
   *  consensus floor. False without `est`. */
  floorExtreme: boolean;
  /** The sharpener: the yield at/above its prior session's est
   *  consensus roof (median 60d). False without `est`. */
  roofBreak: boolean;
} {
  const zone =
    r.range_pos_252 != null && r.range_pos_252 >= RULE_ZONE_THRESHOLD;
  const streak = r.in_high_streak === 1;
  const floorExtreme =
    est != null && est.floorMedian252 != null
    && r.yield_pct <= est.floorMedian252;
  const roofBreak =
    est != null && est.roofMedian60Prior != null
    && r.yield_pct >= est.roofMedian60Prior;
  return { buy: zone || streak, zone, streak, floorExtreme, roofBreak };
}

export interface CurveRuleEvent {
  date: string;
  /** "buy" = the state's 0→1 entry, "sell" = the 1→0 exit. */
  action: "buy" | "sell";
}

/** The rule's event list: the combined state's edges (a null read —
 *  the warm-up — ends a run without an event). */
export function curveRuleEvents(
  rows: DebtRoofFloorLinesRow[],
): CurveRuleEvent[] {
  const events: CurveRuleEvent[] = [];
  let prev: boolean | null = null;
  for (const r of rows) {
    const buy = ruleState(r).buy;
    if (prev != null && buy !== prev) {
      events.push({ date: r.date, action: buy ? "buy" : "sell" });
    }
    prev = buy;
  }
  return events;
}

export interface CurveSignalChart {
  option: EChartsOption;
  band: { startDate: string; endDate: string } | null;
  buys: number;
  sells: number;
}

/** The ONE-curve signal-rule view: the yield against its trailing-year
 *  band (the same client-side re-detection as the roof/floor card's
 *  envelope) with the rule's buy/sell events marked through the SHARED
 *  signal-marker layer — green up-triangle at each BUY entry, red
 *  down-triangle at each SELL exit, the same look as the OHLC trade
 *  markers. `selectedDate` — the history table's selected event date:
 *  that date's marker draws grown + glowing (the template's marker-
 *  click feedback), so a row click and a chart click point at each
 *  other. */
export function buildCurveSignalOption(
  rows: DebtRoofFloorLinesRow[],
  mode: ThemeMode,
  selectedDate?: string | null,
): CurveSignalChart {
  const c = axisColors(mode);
  const dates = rows.map((r) => r.date);
  const yields = rows.map((r) => r.yield_pct);
  const { high, low } = trailingBand(yields);

  const events = curveRuleEvents(rows);
  const yByDate = new Map<string, number | null | undefined>(
    rows.map((r) => [r.date, r.yield_pct]),
  );
  const markerSeries = signalEventScatterSeries(
    events,
    yByDate,
    {
      names: [RULE_BUY_SERIES_NAME, RULE_SELL_SERIES_NAME,
        "No-Action", "No-Buy", "No-Sell"],
      selectedDate: selectedDate ?? null,
      z: 5,
    },
  );
  const buys = events.filter((e) => e.action === "buy").length;
  const sells = events.filter((e) => e.action === "sell").length;

  const firstBandIdx = high.findIndex((v) => v != null);
  const band =
    firstBandIdx >= 0
      ? { startDate: dates[firstBandIdx], endDate: dates[dates.length - 1] }
      : null;

  const legendData = [
    YIELD_SERIES_NAME,
    BAND_HIGH_SERIES_NAME,
    BAND_LOW_SERIES_NAME,
    ...(buys > 0 ? [RULE_BUY_SERIES_NAME] : []),
    ...(sells > 0 ? [RULE_SELL_SERIES_NAME] : []),
  ];

  const option = baseChartOption(mode, {
    legend: { data: legendData, type: "scroll" },
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? `${v.toFixed(3)}%` : "—",
    }),
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => `${v.toFixed(2)}%` },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      {
        type: "line",
        name: YIELD_SERIES_NAME,
        data: yields,
        symbol: "none",
        lineStyle: { width: 1.4, color: MUTED_PALETTE[0] },
        itemStyle: { color: MUTED_PALETTE[0] },
        z: 3,
      },
      bandLine(BAND_HIGH_SERIES_NAME, high, STREAK_HIGH_ACCENT_COLOR),
      bandLine(BAND_LOW_SERIES_NAME, low, STREAK_LOW_ACCENT_COLOR),
      ...markerSeries,
    ],
  });
  return { option, band, buys, sells };
}
