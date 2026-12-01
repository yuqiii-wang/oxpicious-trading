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
 * kit) — and the RSI State overlay (the SHORT-TERM SIGNAL RULE's
 * recent-high gauge at the picked RSI window 30/25: the state-on runs
 * shaded, the Wilder RSI line + its shifted top-2% bar on the third
 * 0-100 axis; the rows carry the rule columns since 2026-12-01, when
 * the former movements table folded into the lines).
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
import { axisColors, commonDataZoom, commonGrid, MUTED_PALETTE } from "@/theme/chart-palette";
import {
  ROOF_COLOR,
  FLOOR_COLOR,
} from "@/shared/charts/roofFloor/colors";
import { rollingExtremes, trendlineSegment } from "@/shared/charts/roofFloor/envelope";
import { buildRoofFloorEstimateState } from "@/shared/charts/roofFloor/estimate";
import {
  STREAK_HIGH_ACCENT_COLOR,
} from "@/shared/charts/streakBands";
import type {
  DebtRfLineWindow,
  DebtRoofFloorLinesRow,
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
 *  30 primary / 25 secondary, the debt-specific grid). Picking one
 *  draws that window's recent-high state shading + the RSI line and
 *  its top-2% bar on the right axis; null = the overlay off. */
export const RF_RSI_WINDOWS = [30, 25] as const;
export type DebtRsiWindow = (typeof RF_RSI_WINDOWS)[number];
export const RF_DEFAULT_RSI_WINDOW: DebtRsiWindow = 30;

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
}

export interface RoofFloorCardArgs {
  /** The lines pivot — the rows ARE the card's date spine (each row
   *  carries the yield + the period-invariant rule columns). */
  rows: DebtRoofFloorLinesRow[];
  /** The estimates pivot — index-aligned with `rows`. */
  estimates: MovAveSpreadRoofFloorEstimateRow[];
  window: DebtRfLineWindow;
  estOn: boolean;
  estMethod: RoofFloorEstimateMethod;
  /** The RSI State overlay's window (null = the overlay off). */
  rsiWindow: DebtRsiWindow | null;
  /** The anchor row's index (null = the latest row). */
  anchorIdx: number | null;
}

/** Build the roof/floor card's option (null-safe upstream: only called
 *  with non-empty, index-aligned rows). */
export function buildRoofFloorOption(
  args: RoofFloorCardArgs,
  mode: ThemeMode,
): RoofFloorCardBuild {
  const { rows, estimates, window: w, estOn, estMethod, rsiWindow, anchorIdx } = args;
  const c = axisColors(mode);
  const dates = rows.map((r) => r.date);
  const yields = rows.map((r) => r.yield_pct);
  const n = rows.length;
  const idx = anchorIdx != null && anchorIdx >= 0 && anchorIdx < n
    ? anchorIdx
    : n - 1;

  // The rolling window bounds (partial windows at the history start —
  // rollingExtremes' rule matches the pipeline's).
  const highLine = rollingExtremes(yields, w, 1);
  const lowLine = rollingExtremes(yields, w, -1);

  // The two anchor trendlines at the anchor date (the line determined
  // by the window's top + 2nd extrema, drawn from the earlier anchor
  // and stopping at the anchor date).
  const f = rfWinFields(rows[idx], w);
  const roofSeg = (() => {
    if (f.high == null || f.highDate == null || f.high2nd == null || f.high2ndDate == null) return null;
    const i1 = dates.indexOf(f.highDate);
    const i2 = dates.indexOf(f.high2ndDate);
    return trendlineSegment(idx, i1, f.high, i2, f.high2nd);
  })();
  const floorSeg = (() => {
    if (f.low == null || f.lowDate == null || f.low2nd == null || f.low2ndDate == null) return null;
    const i1 = dates.indexOf(f.lowDate);
    const i2 = dates.indexOf(f.low2ndDate);
    return trendlineSegment(idx, i1, f.low, i2, f.low2nd);
  })();

  // The est levels (the shared markLine block; inactive unless the
  // estimates rows are index-aligned).
  const fmtValue = (v: number | null | undefined): string =>
    v != null && Number.isFinite(v) ? `${v.toFixed(3)}%` : "—";
  const est = estOn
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
  // the est roof/floor horizontals (per-item lineStyle/label).
  const markData: MarkLineDatum[] = [
    {
      xAxis: dates[idx],
      lineStyle: { type: "dashed", color: c.textColor, width: 1, opacity: 0.75 },
      label: { show: false },
    },
    ...(est?.markLine?.markLine.data as MarkLineDatum[] | undefined ?? []),
  ];

  const line = (over: Partial<LineSeriesOption>): LineSeriesOption => ({
    type: "line",
    symbol: "none",
    sampling: "lttb",
    triggerLineEvent: false,
    ...over,
  });
  const deltaTooltip = {
    tooltip: {
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? `${(v * 100).toFixed(1)} bp` : "—",
    },
  };

  const series: Array<LineSeriesOption | ScatterSeriesOption> = [
    line({
      name: RF_YIELD_SERIES_NAME,
      data: yields,
      lineStyle: { width: 1.4, color: MUTED_PALETTE[0] },
      itemStyle: { color: MUTED_PALETTE[0] },
      z: 3,
      markLine: {
        silent: true,
        symbol: ["none", "none"],
        label: { show: false },
        data: markData,
      },
    }),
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
  ];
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

  // The Δ-since-last-anchor pair on the right axis (raw yield deltas,
  // labeled bp): Δ Low with the dashed zero guide (the break line), Δ
  // High the mirror. Crossing zero = the yield past that side's anchor.
  series.push(line({
    name: rfDeltaLowName(w),
    data: rows.map((r) => r[`change_since_last_low_${w}d`] ?? null),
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
    data: rows.map((r) => r[`change_since_last_high_${w}d`] ?? null),
    yAxisIndex: 1,
    lineStyle: { color: ROOF_COLOR, width: 1.2, opacity: 0.85 },
    z: 3,
    clip: true,
    ...deltaTooltip,
  }));

  // The RSI State overlay (the SHORT-TERM SIGNAL RULE's recent-high
  // gauge at the picked window): the state-on runs shaded on a
  // transparent carrier series (the doc seed's "Recent-high state"),
  // the Wilder RSI line + its shifted top-2% bar on a THIRD axis
  // (0-100 scale — never mixed with the yield / Δ bp axes).
  let rsiAt: number | null = null;
  let rsiBarAt: number | null = null;
  let recentHighAt: boolean | null = null;
  if (rsiWindow != null) {
    const rsiKey = `yrsi_${rsiWindow}` as const;
    const barKey = `yrsi_bar_${rsiWindow}` as const;
    const stateKey = `recent_high_${rsiWindow}` as const;
    const stateRuns: Array<[{ xAxis: string }, { xAxis: string }]> = [];
    let runStart: number | null = null;
    for (let i = 0; i < n; i++) {
      const on = rows[i][stateKey] === 1;
      if (on && runStart == null) runStart = i;
      if (!on && runStart != null) {
        stateRuns.push([{ xAxis: dates[runStart] }, { xAxis: dates[i - 1] }]);
        runStart = null;
      }
    }
    if (runStart != null) {
      stateRuns.push([{ xAxis: dates[runStart] }, { xAxis: dates[n - 1] }]);
    }
    series.push({
      type: "line",
      name: RF_RECENT_HIGH_NAME,
      data: [],
      lineStyle: { opacity: 0 },
      symbol: "none",
      tooltip: { show: false },
      markArea: {
        silent: true,
        itemStyle: { color: STREAK_HIGH_ACCENT_COLOR, opacity: 0.1 },
        label: { show: false },
        data: stateRuns,
      },
      z: 2,
    });
    series.push(line({
      name: rfRsiName(rsiWindow),
      data: rows.map((r) => r[rsiKey] ?? null),
      yAxisIndex: 2,
      lineStyle: { color: MUTED_PALETTE[4], width: 1.1, opacity: 0.9 },
      z: 3,
      clip: true,
      tooltip: {
        valueFormatter: (v: unknown) =>
          typeof v === "number" ? v.toFixed(1) : "—",
      },
    }));
    series.push(line({
      name: rfRsiBarName(rsiWindow),
      data: rows.map((r) => r[barKey] ?? null),
      yAxisIndex: 2,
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

  const legendData = [
    RF_YIELD_SERIES_NAME,
    rfHighName(w),
    rfLowName(w),
    ...(roofSeg != null ? [rfRoofName(w)] : []),
    ...(floorSeg != null ? [rfFloorName(w)] : []),
    rfDeltaLowName(w),
    rfDeltaHighName(w),
    ...(rsiWindow != null
      ? [RF_RECENT_HIGH_NAME, rfRsiName(rsiWindow), rfRsiBarName(rsiWindow)]
      : []),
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
    yAxis: [
      {
        type: "value",
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => `${v.toFixed(2)}%` },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => `${(v * 100).toFixed(0)}` },
        splitLine: { show: false },
      },
      // The RSI State overlay's axis (0-100; shown only while the
      // overlay is on — an unused axis draws nothing but grid space).
      {
        type: "value",
        min: 0,
        max: 100,
        show: rsiWindow != null,
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => `${v.toFixed(0)}` },
        splitLine: { show: false },
      },
    ],
    series,
  });

  const estRow = est?.active ? estimates[idx] : null;
  return {
    option,
    anchorDate: dates[idx],
    estRoof: estRow?.[`roof_${estMethod}_${w}d`] ?? null,
    estFloor: estRow?.[`floor_${estMethod}_${w}d`] ?? null,
    breached: est?.breached ?? false,
    windowLen: Math.min(idx + 1, w),
    rsi: rsiAt,
    rsiBar: rsiBarAt,
    recentHigh: recentHighAt,
  };
}
