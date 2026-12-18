/**
 * Roof/Floor Trendlines card option (analysis.debt_roof_floor_lines +
 * analysis.debt_roof_floor_estimates) — the MA-Spread roof/floor stack
 * ported to a yield series: the yield line, the enabled window's
 * rolling High/Low envelope, the two anchor trendlines at the chosen
 * date (roof through the window's top + 2nd YIELD highs, floor the
 * mirror), their four anchor markers, the vertical anchor line, the
 * Δ-since-last-anchor pair on a right axis (bp), the Est-levels
 * overlay — the picked method's two horizontal dashed lines, built by
 * the SHARED markLine block (@/shared/charts/roofFloor, the MA-Spread
 * kit) — the RSI State overlay (the SHORT-TERM SIGNAL RULE's
 * recent-high gauge at the picked RSI window 30/25/6/60/90: the
 * state-on runs shaded, the Wilder RSI line + its shifted top-2% bar on
 * the third 0-100 axis; the rows carry the rule columns since
 * 2026-12-01, when the former movements table folded into the lines),
 * and the MA Trend overlay (2026-12-16, the debt-window study — the
 * debt-sized SMA 20/60/120 with the above-MA runs shaded; the debt
 * chain y>ma20>ma60>ma120 outread the equity chain on every stat —
 * the chain's stack edges stay data columns, no plot markers).
 *
 * The card's rows ARE the lines pivot (each row carries the yield
 * itself), so the page mounts ONE chart off the ONE roof-floor fetch.
 *
 * Every level is a YIELD level (%): the roof is resistance on the
 * YIELD — a yield pressing its roof = rates stretched HIGH = the bond
 * at its year-LOW price (the debt BUY polarity), the floor the mirror.
 * The est markLine rides the Yield series (one markLine block per
 * series, per-item lineStyle/label — the MA-Spread merge rule) together
 * with the vertical anchor line. The series names resolve the
 * ui.debt.roof-floor doc seed's {{w}} / {{rsw}} templates byte-
 * identically (derivePlotInfo matches semantics by name).
 */
import type { EChartsOption, LineSeriesOption, ScatterSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  DOWN_COLOR,
  MUTED_PALETTE,
  UP_COLOR,
} from "@/theme/chart-palette";
import {
  ROOF_COLOR,
  FLOOR_COLOR,
} from "@/shared/charts/roofFloor/colors";
import { rollingExtremes, trendlineSegment } from "@/shared/charts/roofFloor/envelope";
import { buildRoofFloorEstimateState } from "@/shared/charts/roofFloor/estimate";
import type {
  DebtRfLineWindow,
  DebtRoofFloorLinesRow,
  RsiRankPeriod,
} from "@shared/types";
import type { MovAveSpreadRoofFloorEstimateRow, RoofFloorEstimateMethod } from "@shared/types";

/** The card's windows (published sessions) — the pipeline's
 * ROOF_FLOOR_WINDOWS; the 20d is not a roof/floor window. */
export const RF_WINDOWS = [60, 120, 252, 504, 756, 1260] as const;
export const RF_DEFAULT_WINDOW: DebtRfLineWindow = 252;
/** The default estimate method — the cross-method consensus (the
 *  MA-Spread default; on trending yields the median brackets the yield
 *  on ~95% of rows where the two-point trendline may cross itself). */
export const RF_DEFAULT_METHOD: RoofFloorEstimateMethod = "median";

/** The RSI State row's windows — the SHORT-TERM SIGNAL RULE's Wilder
 *  RSI-of-the-yield windows (the pipeline's curve_rule_rsi_windows —
 *  30 primary / 25 secondary / 6 the fastest, the debt-specific grid;
 *  6 added 2026-12-02, user-directed "rsi 6 should also be present";
 *  60 + 90 the LONG windows of the 2026-12-16 debt-window study —
 *  temp_scripts/debt_stm_stats_study_2026-12-16.py: the recent-high
 *  entries at 60/90 carry the debt edge, the equity grid 6-20 measures
 *  weakest on credit >=1Y).
 *  Picking one draws that window's RSI line and its top-2% bar on the
 *  bottom-biased right axis; null = no RSI line drawn. */
export const RF_RSI_WINDOWS = [30, 25, 6, 60, 90] as const;
export type DebtRsiWindow = (typeof RF_RSI_WINDOWS)[number];
export const RF_DEFAULT_RSI_WINDOW: DebtRsiWindow = 30;

/** The RSI Top-% history-rank shade options (analysis.debt_rsi_ranks —
 *  exact mirror of MaSpread's RSI_TOP_PCTS): splits `pct` evenly across
 *  the two ends of the series' own ordinal RSI-rank axis (top pct/2 = yield RSI
 *  high / UP_COLOR, bottom pct/2 = yield RSI low / DOWN_COLOR). */
export const RF_RSI_TOP_PCTS = [0.01, 0.02, 0.03, 0.05, 0.1] as const;
const RF_RSI_SHADE_BASE_OPACITY = 0.18;

/** The pct AUTO-ARMED when an RSI window is picked — the 2026-12-16
 *  debt-window study's debt-optimal cut (tail 5%: hit 72.8-77.3% on
 *  credit >=1Y vs 65-69% at 1%, the equity-mirrored first entry). */
export const RF_DEFAULT_RSI_PCT = 0.05;

/** The MA TREND row's windows (2026-12-16, the same study — "for debt
 *  ma20 can be more useful than ma5 for debt is less volatile"): the
 *  pipeline's CURVE_RULE_MA_WINDOWS, the debt-sized SMA set. Picking one
 *  draws that SMA line and shades the yield-above-MA runs (the
 *  rising-yield arrangement); no event markers on the plot
 *  (user-directed 2026-12-17). */
export const RF_MA_WINDOWS = [20, 60, 120] as const;
export type DebtMaWindow = (typeof RF_MA_WINDOWS)[number];
export const RF_DEFAULT_MA_WINDOW: DebtMaWindow = 20;

/** What ONE RSI shade unit is (the Movements card's units row):
 *  "dates" = the by-date rank shading (every qualifying day counts);
 *  "periods" = the INCREMENTAL PERIOD COUNTER — the pct is a target in
 *  period units against the series' biz-day count (the day threshold
 *  widens 5% at a time until both sides reach it); pct and fill order
 *  are part of the count, so either change refetches. */
export type RsiUnits = "dates" | "periods";

/** Identity-stable empty default (a fresh [] per render dirties the
 *  option memo and forces a full notMerge rebuild). */
const NO_PERIODS: RsiRankPeriod[] = [];

/** Chip labels of the est-method picker (the MA-Spread naming). */
export const RF_METHOD_LABELS: Record<RoofFloorEstimateMethod, string> = {
  trendline: "Trendline",
  donchian: "Donchian",
  quantile: "Quantile",
  channel: "Channel",
  boll: "Boll",
  median: "Median",
};

/** Series names — {{w}} / {{rsw}} resolve into the ui.debt.roof-floor
 *  doc seed byte-identically (derivePlotInfo matches semantics by
 *  name). */
export const RF_YIELD_SERIES_NAME = "Yield";
export const rfHighName = (w: DebtRfLineWindow) => `High(${w}d)`;
export const rfLowName = (w: DebtRfLineWindow) => `Low(${w}d)`;
export const rfRoofName = (w: DebtRfLineWindow) => `Roof(${w}d)`;
export const rfFloorName = (w: DebtRfLineWindow) => `Floor(${w}d)`;
export const rfDeltaLowName = (w: DebtRfLineWindow) => `Δ Low(${w}d)`;
export const rfDeltaHighName = (w: DebtRfLineWindow) => `Δ High(${w}d)`;
export const rfRsiName = (w: DebtRsiWindow) => `RSI(${w})`;
export const rfRsiBarName = (w: DebtRsiWindow) => `RSI(${w}) bar`;
/** The recent-high state's shading carrier series (transparent line
 *  whose markArea spans the state-on runs — the doc seed's series
 *  entry with this exact name). */
export const RF_RECENT_HIGH_NAME = "Recent-high state";

/** The MA Trend overlay's series names (the yield SMA line + the
 *  above-MA shade; the stack edges stay data columns — no markers on
 *  the plot, user-directed 2026-12-17). */
export const rfMaName = (w: DebtMaWindow) => `MA(${w})`;
export const RF_MA_ABOVE_NAME = "Above-MA state";

/** Per-window fields picked off one pivoted lines row. */
function rfWinFields(r: DebtRoofFloorLinesRow, w: DebtRfLineWindow) {
  return {
    high: r[`high_${w}d`] ?? null,
    highDate: r[`high_date_${w}d`] ?? null,
    high2nd: r[`high_2nd_${w}d`] ?? null,
    high2ndDate: r[`high_2nd_date_${w}d`] ?? null,
    low: r[`low_${w}d`] ?? null,
    lowDate: r[`low_date_${w}d`] ?? null,
    low2nd: r[`low_2nd_${w}d`] ?? null,
    low2ndDate: r[`low_2nd_date_${w}d`] ?? null,
    changeSinceLastLow: r[`change_since_last_low_${w}d`] ?? null,
    changeSinceLastHigh: r[`change_since_last_high_${w}d`] ?? null,
  };
}

/** One markLine datum of the merged block (the vertical anchor line +
 *  the shared est block's horizontals). */
interface MarkLineDatum {
  xAxis?: string;
  yAxis?: number;
  lineStyle?: { type: "dashed"; color?: string; width: number; opacity: number };
  label?: { show: boolean; color?: string; fontSize?: number; formatter?: string };
}

/** One anchor marker (filled = the 1st anchor, hollow = the 2nd). */
interface RfAnchorItem {
  value: [number, number];
  symbol: string;
  symbolRotate: number;
  itemStyle: { color: string; borderColor: string; borderWidth: number };
}

export interface RoofFloorCardBuild {
  option: EChartsOption;
  /** The anchor date the overlays draw at (null on an empty pick). */
  anchorDate: string | null;
  /** The anchor date's est levels under the picked method (the
   *  caption + AI-Ask state read them). */
  estRoof: number | null;
  estFloor: number | null;
  breached: boolean;
  /** The window's real length at the anchor date (a partial window at
   *  the series' history start states itself in the caption). */
  windowLen: number;
  /** The RSI overlay's reading at the anchor date (null = the overlay
   *  is off or the row predates the bar's warm-up). */
  rsi: number | null;
  rsiBar: number | null;
  /** Whether the RSI state reads ON at the anchor date (null = no
   *  reading). */
  recentHigh: boolean | null;
  /** The MA Trend overlay's reading at the anchor date (null = the
   *  overlay is off or the row predates the SMA's warm-up). */
  maValue: number | null;
  /** 1 = the yield at/above its SMA (the rising-yield arrangement). */
  maState: boolean | null;
  /** The alignment chain y>ma20>ma60>ma120's 0..3 leg score (null
   *  before every leg warms up). */
  alignScore: number | null;
}

export interface RoofFloorCardArgs {
  /** The lines pivot — the rows ARE the card's date spine (each row
   *  carries the yield + the period-invariant rule columns + RSI ranks). */
  rows: DebtRoofFloorLinesRow[];
  /** The estimates pivot — index-aligned with `rows`. */
  estimates: MovAveSpreadRoofFloorEstimateRow[];
  /** Active roof/floor window (mutually exclusive with RSI; null = off). */
  window: DebtRfLineWindow | null;
  estOn: boolean;
  estMethod: RoofFloorEstimateMethod;
  /** The RSI State overlay's window (mutually exclusive with `window`; null = off). */
  rsiWindow: DebtRsiWindow | null;
  /** The MA Trend overlay's window (mutually exclusive with `window` /
   *  `rsiWindow` — the page guarantees it; null = off). */
  maWindow?: DebtMaWindow | null;
  /** The RSI Top-% history-rank shade fraction (e.g. 0.01 = 1% split into
   *  top 0.5% + bottom 0.5%; mutually exclusive with `window`; null = off). */
  rsiTopPct: number | null;
  /** What ONE shade unit is (default "dates"): "periods" draws the
   *  fetched RSI history-rank periods instead of the per-date bands. */
  rsiUnits?: RsiUnits;
  /** The periods payload (GET /api/analysis/debt/rsi-periods at the
   *  active pct); unused in the "dates" units mode. */
  rsiPeriods?: RsiRankPeriod[];
  /** The anchor row's index (null = the latest row). */
  anchorIdx: number | null;
}

/** Build the Top-% history-rank shade overlays (exact mirror of MaSpread's
 *  buildRsiRankShades): splits `rsiTopPct` evenly across the two ends of
 *  the series' own ordinal RSI-rank axis (analysis.debt_rsi_ranks) —
 *  green where the yield RSI ranked within top pct/2 (rates high / bond
 *  low), red where within bottom pct/2 (rates low / bond high); stacking
 *  windows deepen opacity. */
function buildDebtRsiRankShades(
  rows: DebtRoofFloorLinesRow[],
  dates: string[],
  rsiTopPct: number,
  activeRsi: DebtRsiWindow | null,
): Array<{
  label: string;
  accent: string;
  data: Array<[{ xAxis: string; itemStyle: { color: string; opacity: number } }, { xAxis: string }]>;
}> {
  const shadeWindows: readonly DebtRsiWindow[] =
    activeRsi != null ? [activeRsi] : RF_RSI_WINDOWS;
  const totals = new Map<DebtRsiWindow, number>();
  for (const r of rows) {
    for (const w of shadeWindows) {
      const rk = r[`rank_yrsi_${w}`];
      if (rk != null && rk > (totals.get(w) ?? 0)) totals.set(w, rk);
    }
  }
  const cutoffs = new Map<DebtRsiWindow, number>();
  for (const [w, total] of totals) {
    cutoffs.set(w, Math.max(1, Math.ceil((rsiTopPct / 2) * total)));
  }
  const buildRuns = (side: "rise" | "drop") => {
    const runs: Array<{ start: string; end: string; count: number }> = [];
    let cur: { start: string; end: string; count: number } | null = null;
    for (let i = 0; i < rows.length; i++) {
      let count = 0;
      const r = rows[i];
      for (const w of shadeWindows) {
        const rk = r[`rank_yrsi_${w}`];
        const total = totals.get(w);
        const cutoff = cutoffs.get(w);
        if (rk == null || total == null || cutoff == null) continue;
        if (side === "rise" && rk <= cutoff) count += 1;
        else if (side === "drop" && rk > total - cutoff) count += 1;
      }
      if (count > 0) {
        const dt = dates[i];
        if (cur != null && cur.count === count) {
          cur.end = dt;
        } else {
          cur = { start: dt, end: dt, count };
          runs.push(cur);
        }
      } else {
        cur = null;
      }
    }
    return runs;
  };
  const toRects = (
    runs: Array<{ start: string; end: string; count: number }>,
    accent: string,
  ) =>
    runs.map((r) => [
      {
        xAxis: r.start,
        itemStyle: {
          color: accent,
          opacity: Math.min(RF_RSI_SHADE_BASE_OPACITY * r.count, 0.8),
        },
      },
      { xAxis: r.end },
    ] as [{ xAxis: string; itemStyle: { color: string; opacity: number } }, { xAxis: string }]);

  const halfPct = Math.round(rsiTopPct * 500) / 10;
  const wLabel = shadeWindows.length === 1 ? `RSI${shadeWindows[0]} ` : "";
  const riseRuns = buildRuns("rise");
  const dropRuns = buildRuns("drop");
  const out: Array<{
    label: string;
    accent: string;
    data: Array<[{ xAxis: string; itemStyle: { color: string; opacity: number } }, { xAxis: string }]>;
  }> = [];
  if (riseRuns.length > 0) {
    out.push({
      label: `${wLabel}Rise ${halfPct}%`,
      accent: UP_COLOR,
      data: toRects(riseRuns, UP_COLOR),
    });
  }
  if (dropRuns.length > 0) {
    out.push({
      label: `${wLabel}Drop ${halfPct}%`,
      accent: DOWN_COLOR,
      data: toRects(dropRuns, DOWN_COLOR),
    });
  }
  return out;
}

/** Build the "periods" unit mode's shade overlays — the incremental
 *  period counter's output (GET /api/analysis/debt/rsi-periods at the
 *  picked pct + fill order): ONE rect PER PERIOD, a maximal run of
 *  consecutive same-side qualifying days of at most 5 days. Unlike the
 *  date mode the pct is a target in PERIOD units against the series'
 *  biz-day count — the counter widened the day threshold until both
 *  sides reached it — so the shaded dates are a different, wider set
 *  than buildDebtRsiRankShades'. Every date sits in at most one period
 *  (the first window in fill order takes it), so the rects never stack:
 *  each draws the flat base fill. */
type RsiPeriodRect = [
  { xAxis: string; itemStyle: { color: string; opacity: number } },
  { xAxis: string },
];

function buildDebtRsiPeriodShades(
  periods: RsiRankPeriod[],
  dates: string[],
  rsiTopPct: number,
): Array<{ label: string; accent: string; data: RsiPeriodRect[] }> {
  const axisDates = new Set(dates);
  const rects = (side: "rise" | "drop", accent: string): RsiPeriodRect[] =>
    periods
      .filter(
        (p) => p.side === side && axisDates.has(p.start_date) && axisDates.has(p.end_date),
      )
      .map((p): RsiPeriodRect => [
        { xAxis: p.start_date, itemStyle: { color: accent, opacity: RF_RSI_SHADE_BASE_OPACITY } },
        { xAxis: p.end_date },
      ]);
  const halfPct = Math.round(rsiTopPct * 500) / 10;
  const out: Array<{ label: string; accent: string; data: RsiPeriodRect[] }> = [];
  const riseRects = rects("rise", UP_COLOR);
  const dropRects = rects("drop", DOWN_COLOR);
  if (riseRects.length > 0) {
    out.push({ label: `Rise periods ${halfPct}%`, accent: UP_COLOR, data: riseRects });
  }
  if (dropRects.length > 0) {
    out.push({ label: `Drop periods ${halfPct}%`, accent: DOWN_COLOR, data: dropRects });
  }
  return out;
}

/** Build the Movements card's option (null-safe upstream: only called
 *  with non-empty, index-aligned rows). Roof/Floor Trendlines and RSI
 *  are mutually exclusive overlays — at most one owns the chart and the
 *  single bottom-biased right axis (MaSpread's 0-400 headroom pattern). */
export function buildRoofFloorOption(
  args: RoofFloorCardArgs,
  mode: ThemeMode,
): RoofFloorCardBuild {
  const {
    rows,
    estimates,
    window: w,
    estOn,
    estMethod,
    rsiWindow,
    maWindow,
    rsiTopPct,
    rsiUnits,
    rsiPeriods = NO_PERIODS,
    anchorIdx,
  } = args;
  const showRf = w != null;
  const activeRsi = !showRf ? rsiWindow : null;
  const activeRsiTopPct = !showRf ? rsiTopPct : null;
  const activeRsiUnits: RsiUnits = !showRf ? (rsiUnits ?? "dates") : "dates";
  // The MA Trend overlay (2026-12-16, the debt-window study) — active
  // only when neither Roof/Floor nor any RSI pick is on (the page
  // guarantees the mutual exclusion; the pct-only shade state keeps
  // precedence here like the RSI line does).
  const activeMa: DebtMaWindow | null =
    !showRf && activeRsi == null && activeRsiTopPct == null
      ? (maWindow ?? null)
      : null;
  const c = axisColors(mode);
  const dates = rows.map((r) => r.date);
  const yields = rows.map((r) => r.yield_pct);
  const n = rows.length;
  const idx = anchorIdx != null && anchorIdx >= 0 && anchorIdx < n
    ? anchorIdx
    : n - 1;

  // Roof/Floor envelope, anchor trendlines, and est levels (only when a
  // Roof/Floor window is active).
  const highLine = showRf ? rollingExtremes(yields, w, 1) : null;
  const lowLine = showRf ? rollingExtremes(yields, w, -1) : null;
  const f = showRf ? rfWinFields(rows[idx], w) : null;
  const roofSeg = (() => {
    if (f == null || f.high == null || f.highDate == null || f.high2nd == null || f.high2ndDate == null) return null;
    const i1 = dates.indexOf(f.highDate);
    const i2 = dates.indexOf(f.high2ndDate);
    return trendlineSegment(idx, i1, f.high, i2, f.high2nd);
  })();
  const floorSeg = (() => {
    if (f == null || f.low == null || f.lowDate == null || f.low2nd == null || f.low2ndDate == null) return null;
    const i1 = dates.indexOf(f.lowDate);
    const i2 = dates.indexOf(f.low2ndDate);
    return trendlineSegment(idx, i1, f.low, i2, f.low2nd);
  })();

  const fmtValue = (v: number | null | undefined): string =>
    v != null && Number.isFinite(v) ? `${v.toFixed(3)}%` : "—";
  const est = showRf && estOn
    ? buildRoofFloorEstimateState({
        n,
        roofFloorWindow: w,
        roofFloorClickIdx: idx,
        estRows: estimates,
        estMethod,
        fmtValue,
      })
    : null;

  // One markLine block on the Yield series: the vertical anchor line +
  // the est roof/floor horizontals when Roof/Floor est levels are on.
  const markData: MarkLineDatum[] = [
    ...(showRf || activeRsi != null
      ? [
          {
            xAxis: dates[idx],
            lineStyle: { type: "dashed" as const, color: c.textColor, width: 1, opacity: 0.75 },
            label: { show: false },
          },
        ]
      : []),
    ...(est?.markLine?.markLine.data as MarkLineDatum[] | undefined ?? []),
  ];

  const line = (over: Partial<LineSeriesOption>): LineSeriesOption => ({
    type: "line",
    symbol: "none",
    sampling: "lttb",
    triggerLineEvent: false,
    ...over,
  });

  const series: Array<LineSeriesOption | ScatterSeriesOption> = [
    line({
      name: RF_YIELD_SERIES_NAME,
      data: yields,
      lineStyle: { width: 1.4, color: MUTED_PALETTE[0] },
      itemStyle: { color: MUTED_PALETTE[0] },
      z: 3,
      ...(markData.length > 0
        ? {
            markLine: {
              silent: true,
              symbol: ["none", "none"],
              label: { show: false },
              data: markData,
            },
          }
        : {}),
    }),
  ];

  let deltaStep = 0.01;
  if (showRf && highLine != null && lowLine != null && f != null) {
    series.push(
      line({
        name: rfHighName(w),
        data: highLine,
        lineStyle: { color: ROOF_COLOR, width: 1, type: "dashed", opacity: 0.55 },
        z: 4,
        clip: true,
      }),
      line({
        name: rfLowName(w),
        data: lowLine,
        lineStyle: { color: FLOOR_COLOR, width: 1, type: "dashed", opacity: 0.55 },
        z: 4,
        clip: true,
      }),
    );
    if (roofSeg != null) {
      series.push(line({
        name: rfRoofName(w),
        data: roofSeg,
        lineStyle: { color: ROOF_COLOR, width: 1.8 },
        z: 12,
        clip: true,
      }));
    }
    if (floorSeg != null) {
      series.push(line({
        name: rfFloorName(w),
        data: floorSeg,
        lineStyle: { color: FLOOR_COLOR, width: 1.8 },
        z: 12,
        clip: true,
      }));
    }

    // The four anchor markers (filled = the 1st anchor, hollow = the
    // 2nd; triangles point up on the roof side, down on the floor side).
    const anchors: RfAnchorItem[] = [];
    if (roofSeg != null && f.high != null && f.high2nd != null) {
      anchors.push(
        { value: [dates.indexOf(f.highDate), f.high], symbol: "triangle", symbolRotate: 0, itemStyle: { color: ROOF_COLOR, borderColor: ROOF_COLOR, borderWidth: 1 } },
        { value: [dates.indexOf(f.high2ndDate), f.high2nd], symbol: "triangle", symbolRotate: 0, itemStyle: { color: "transparent", borderColor: ROOF_COLOR, borderWidth: 1.5 } },
      );
    }
    if (floorSeg != null && f.low != null && f.low2nd != null) {
      anchors.push(
        { value: [dates.indexOf(f.lowDate), f.low], symbol: "triangle", symbolRotate: 180, itemStyle: { color: FLOOR_COLOR, borderColor: FLOOR_COLOR, borderWidth: 1 } },
        { value: [dates.indexOf(f.low2ndDate), f.low2nd], symbol: "triangle", symbolRotate: 180, itemStyle: { color: "transparent", borderColor: FLOOR_COLOR, borderWidth: 1.5 } },
      );
    }
    if (anchors.length > 0) {
      series.push({
        type: "scatter",
        name: "_rfAnchors",
        data: anchors,
        symbolSize: 9,
        z: 13,
        tooltip: { show: false },
      });
    }

    // The Δ-since-last-anchor pair on the single bottom-biased right
    // axis (MaSpread's 0-400 headroom pattern: [-deltaStep, +deltaStep]
    // occupies the bottom quarter [0%, 25%] with 0 pinned at 12.5%,
    // leaving the upper 75% clear for Yield + Roof/Floor). Keeping raw
    // series values on [-deltaStep, 7*deltaStep] preserves exact
    // tooltip / AI-Ask readings without an inverse transform.
    const deltaLowData = rows.map((r) => r[`change_since_last_low_${w}d`] ?? null);
    const deltaHighData = rows.map((r) => r[`change_since_last_high_${w}d`] ?? null);
    let deltaRawMaxAbs = 0;
    for (const arr of [deltaLowData, deltaHighData]) {
      for (const v of arr) {
        if (v != null && Number.isFinite(v)) {
          deltaRawMaxAbs = Math.max(deltaRawMaxAbs, Math.abs(v));
        }
      }
    }
    deltaStep = Math.max(1, Math.ceil(deltaRawMaxAbs * 100)) / 100;

    const deltaTooltip = {
      tooltip: {
        valueFormatter: (v: unknown) =>
          typeof v === "number" ? `${(v * 100).toFixed(1)} bp` : "—",
      },
    };
    series.push(line({
      name: rfDeltaLowName(w),
      data: deltaLowData,
      yAxisIndex: 1,
      lineStyle: { color: FLOOR_COLOR, width: 1.2, opacity: 0.85 },
      z: 3,
      clip: true,
      ...deltaTooltip,
      markLine: {
        silent: true,
        symbol: ["none", "none"],
        label: { show: false },
        lineStyle: { type: "dashed", color: c.axisLineColor, width: 1, opacity: 0.55 },
        data: [{ yAxis: 0 }],
      },
    }));
    series.push(line({
      name: rfDeltaHighName(w),
      data: deltaHighData,
      yAxisIndex: 1,
      lineStyle: { color: ROOF_COLOR, width: 1.2, opacity: 0.85 },
      z: 3,
      clip: true,
      ...deltaTooltip,
    }));
  }

  // The RSI Top-% history-rank shade overlays (analysis.debt_rsi_ranks
  // — exact mirror of MaSpread's buildRsiRankShades): green = yield RSI
  // top pct/2 (rates high / bond low), red = bottom pct/2 (rates low /
  // bond high). The "periods" units mode swaps the per-date bands for
  // the incremental period counter's rects. Scoped to activeRsi when
  // picked, or all windows when only a pct is picked.
  const rsiShades = activeRsiTopPct != null
    ? (
        activeRsiUnits === "periods" && rsiPeriods.length > 0
          ? buildDebtRsiPeriodShades(rsiPeriods, dates, activeRsiTopPct)
          : buildDebtRsiRankShades(rows, dates, activeRsiTopPct, activeRsi)
      )
    : [];
  for (const sh of rsiShades) {
    series.push({
      type: "line",
      name: sh.label,
      data: [],
      symbol: "none",
      lineStyle: { opacity: 0 },
      itemStyle: { color: sh.accent },
      tooltip: { show: false },
      markArea: {
        silent: true,
        label: { show: false },
        data: sh.data,
      },
      z: 1,
    });
  }

  // The RSI State overlay lines (mutually exclusive with Roof/Floor):
  // Wilder RSI + shifted top-2% bar on the single bottom-biased right
  // axis (0-400 → RSI 0-100 occupies the bottom quarter).
  let rsiAt: number | null = null;
  let rsiBarAt: number | null = null;
  let recentHighAt: boolean | null = null;
  if (activeRsi != null) {
    const rsiKey = `yrsi_${activeRsi}` as const;
    const barKey = `yrsi_bar_${activeRsi}` as const;
    const stateKey = `recent_high_${activeRsi}` as const;
    series.push(line({
      name: rfRsiName(activeRsi),
      data: rows.map((r) => r[rsiKey] ?? null),
      yAxisIndex: 1,
      lineStyle: { color: MUTED_PALETTE[4], width: 1.1, opacity: 0.9 },
      z: 3,
      clip: true,
      tooltip: {
        valueFormatter: (v: unknown) =>
          typeof v === "number" ? v.toFixed(1) : "—",
      },
    }));
    series.push(line({
      name: rfRsiBarName(activeRsi),
      data: rows.map((r) => r[barKey] ?? null),
      yAxisIndex: 1,
      lineStyle: { color: MUTED_PALETTE[5], width: 1, type: "dashed", opacity: 0.8 },
      z: 3,
      clip: true,
      tooltip: {
        valueFormatter: (v: unknown) =>
          typeof v === "number" ? v.toFixed(1) : "—",
      },
    }));
    const at = rows[idx];
    rsiAt = at[rsiKey] ?? null;
    rsiBarAt = at[barKey] ?? null;
    recentHighAt = at[stateKey] == null ? null : at[stateKey] === 1;
  }

  // The MA Trend overlay (2026-12-16, the debt-window study): the
  // picked SMA on the LEFT axis (a yield level) and the above-MA runs
  // shaded (the rising-yield arrangement — the bond-unfriendly side).
  // No event markers on the plot (user-directed 2026-12-17 "do not show
  // up/down triangle markers on plot chart") — the stack edges stay
  // data columns; the caption readout carries the chain score.
  let maAt: number | null = null;
  let maStateAt: boolean | null = null;
  let alignScoreAt: number | null = null;
  if (activeMa != null) {
    const maKey = `yma_${activeMa}` as const;
    const stateKey = `yma_state_${activeMa}` as const;
    // The above-MA runs (state 1), one rect per run — the RSI shade
    // carriers' exact pattern.
    const runs: Array<{ start: string; end: string }> = [];
    let cur: { start: string; end: string } | null = null;
    for (let i = 0; i < n; i++) {
      if (rows[i][stateKey] === 1) {
        const dt = dates[i];
        if (cur != null) cur.end = dt;
        else {
          cur = { start: dt, end: dt };
          runs.push(cur);
        }
      } else {
        cur = null;
      }
    }
    if (runs.length > 0) {
      series.push({
        type: "line",
        name: RF_MA_ABOVE_NAME,
        data: [],
        symbol: "none",
        lineStyle: { opacity: 0 },
        itemStyle: { color: DOWN_COLOR },
        tooltip: { show: false },
        markArea: {
          silent: true,
          label: { show: false },
          data: runs.map((r) => [
            { xAxis: r.start, itemStyle: { color: DOWN_COLOR, opacity: RF_RSI_SHADE_BASE_OPACITY } },
            { xAxis: r.end },
          ]),
        },
        z: 1,
      });
    }
    series.push(line({
      name: rfMaName(activeMa),
      data: rows.map((r) => r[maKey] ?? null),
      lineStyle: { color: MUTED_PALETTE[2], width: 1.3, opacity: 0.95 },
      z: 4,
      clip: true,
    }));
    const at = rows[idx];
    maAt = at[maKey] ?? null;
    maStateAt = at[stateKey] == null ? null : at[stateKey] === 1;
    alignScoreAt = at.ma_align_score ?? null;
  }

  const legendData: Array<string | { name: string; icon: string }> = [
    RF_YIELD_SERIES_NAME,
    ...(showRf
      ? [
          rfHighName(w),
          rfLowName(w),
          ...(roofSeg != null ? [rfRoofName(w)] : []),
          ...(floorSeg != null ? [rfFloorName(w)] : []),
          rfDeltaLowName(w),
          rfDeltaHighName(w),
        ]
      : []),
    ...(activeRsi != null
      ? [rfRsiName(activeRsi), rfRsiBarName(activeRsi)]
      : []),
    ...(activeMa != null ? [rfMaName(activeMa)] : []),
    ...rsiShades.map((sh) => ({ name: sh.label, icon: "rect" })),
  ];

  // Single exclusive bottom-biased right axis (MaSpread's 0-400 headroom
  // pattern): Δ bp when Roof/Floor is active, RSI 0-100 when RSI is
  // active, hidden when neither overlay is active.
  const rightAxis = showRf
    ? {
        type: "value" as const,
        min: -deltaStep,
        max: 7 * deltaStep,
        interval: deltaStep,
        axisLine: { show: true, lineStyle: { color: c.axisLineColor } },
        axisLabel: {
          color: c.textColor,
          fontSize: 9,
          formatter: (v: number) => {
            if (v > deltaStep * 1.001) return "";
            const bp = Math.round(v * 100) || 0;
            return `${bp}bp`;
          },
        },
        axisPointer: { label: { show: false } },
        splitLine: { show: false },
      }
    : {
        type: "value" as const,
        min: 0,
        max: 400,
        interval: 50,
        show: activeRsi != null,
        axisLine: { show: true, lineStyle: { color: c.axisLineColor } },
        axisLabel: {
          color: c.textColor,
          fontSize: 9,
          formatter: (v: number) => (v <= 100 ? `${v.toFixed(0)}` : ""),
        },
        axisPointer: { label: { show: false } },
        splitLine: { show: false },
      };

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
    yAxis: [
      {
        type: "value",
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => `${v.toFixed(2)}%` },
        axisPointer: {
          label: {
            formatter: ({ value }: { value: unknown }) =>
              typeof value === "number" ? `${value.toFixed(2)}%` : "",
          },
        },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      rightAxis,
    ],
    series,
  });

  const estRow = showRf && est?.active ? estimates[idx] : null;
  return {
    option,
    anchorDate: dates[idx],
    estRoof: showRf ? (estRow?.[`roof_${estMethod}_${w}d`] ?? null) : null,
    estFloor: showRf ? (estRow?.[`floor_${estMethod}_${w}d`] ?? null) : null,
    breached: showRf ? (est?.breached ?? false) : false,
    windowLen: showRf ? Math.min(idx + 1, w) : 0,
    rsi: rsiAt,
    rsiBar: rsiBarAt,
    recentHigh: recentHighAt,
    maValue: maAt,
    maState: maStateAt,
    alignScore: alignScoreAt,
  };
}
