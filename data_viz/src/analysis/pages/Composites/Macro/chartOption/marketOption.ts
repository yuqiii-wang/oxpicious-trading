/**
 * Market regime + market daily options of the Commons "Macro" page — two
 * builders over the market-level tables of analysis.macro_analytics:
 *
 *   buildRegimeOption   analysis.macro_market_regime — per calendar
 *                       half-year, the picked view's correlations as
 *                       grouped bars and its optional share / spread as a
 *                       line on the right axis (a static bar chart)
 *   buildMarketDailyOption  analysis.macro_market_daily — per ChinaBond
 *                       curve date, the picked view's overnight moves and
 *                       CN answers (bars / lines on the left / right axis)
 *                       — the market panel's ONE time chart, keeping the
 *                       commonDataZoom time slider
 *
 * Values are the table's stored ones, except a series' `displayScale`
 * (the only display-side unit conversion — stored yuan → 亿 shown).
 */
import type { BarSeriesOption, EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  CNUS_CGB_COLOR,
  CNUS_UST_COLOR,
  MUTED_PALETTE,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { MacroMarketDailyRow, MacroMarketRegimeRow } from "@shared/types";
import {
  fmtCorr,
  fmtSigned,
  halfYearLabel,
  type MarketSeriesColor,
  type MarketViewSpec,
  type RegimeBarCol,
  type RegimeLineSpec,
} from "../constants";

const axisLabel = (color: string) => ({ color, fontSize: 9 });

/** The regime chart's bar colors — one per bar of the picked view. */
const BAR_COLORS = [MUTED_PALETTE[0], MUTED_PALETTE[1], MUTED_PALETTE[5], MUTED_PALETTE[3]];

/** A symmetric bound for a correlation axis. */
function corrBound(values: (number | null)[]): number {
  const maxAbs = values.reduce((m, v) => (v == null ? m : Math.max(m, Math.abs(v))), 0);
  return Math.min(1, Math.max(0.5, Math.ceil(maxAbs * 10) / 10));
}

function line(
  name: string,
  data: (number | null)[],
  extra: Partial<LineSeriesOption> = {},
): LineSeriesOption {
  return {
    type: "line",
    name,
    data,
    showSymbol: false,
    connectNulls: true,
    sampling: "lttb",
    triggerLineEvent: false,
    ...extra,
  };
}

function zeroLine(color: string): NonNullable<LineSeriesOption["markLine"]> {
  return {
    silent: true,
    symbol: "none",
    lineStyle: { color, type: "solid", width: 1 },
    label: { show: false },
    data: [{ yAxis: 0 }],
  };
}

/** The per-half-year regime chart of one view. `bars` are correlation
 *  columns (left axis, symmetric, a zero line); `line` — when the view
 *  has one — is a share (0..1, drawn in % on the right axis) or a spread
 *  in pp (right axis, its own scale). */
export function buildRegimeOption(
  rows: MacroMarketRegimeRow[],
  bars: ReadonlyArray<{ col: RegimeBarCol; label: string }>,
  lineSpec: RegimeLineSpec | null,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const labels = rows.map((r) => halfYearLabel(r.date));
  const columns = bars.map((b) => rows.map((r) => r[b.col] ?? null));
  const bound = corrBound(columns.flat());
  const series: Array<BarSeriesOption | LineSeriesOption> = bars.map((b, i) => ({
    type: "bar",
    name: b.label,
    data: columns[i],
    barMaxWidth: 22,
    itemStyle: { color: BAR_COLORS[i % BAR_COLORS.length], opacity: 0.8 },
    emphasis: { focus: "series" },
    tooltip: { valueFormatter: fmtCorr },
    ...(i === 0 ? { markLine: zeroLine(c.axisLineColor) } : {}),
  }));
  const yAxes: NonNullable<EChartsOption["yAxis"]>[] = [
    {
      type: "value",
      name: "corr",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: -bound,
      max: bound,
      axisLabel: axisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
  ];
  if (lineSpec != null) {
    const lineVals = rows.map((r) => r[lineSpec.col] ?? null);
    let lo = 0;
    let hi = 0;
    for (const v of lineVals) {
      if (v == null) continue;
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
    }
    yAxes.push({
      type: "value",
      name: lineSpec.axisName,
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      ...(lineSpec.unit === "share" ? { min: 0, max: 100 } : { min: lo, max: hi }),
      scale: lineSpec.unit === "pp",
      axisLabel: axisLabel(c.textColor),
      splitLine: { show: false },
    });
    series.push(line(lineSpec.label, lineVals.map((v) =>
      (lineSpec.unit === "share" && v != null ? v * 100 : v)), {
      yAxisIndex: 1,
      showSymbol: true,
      symbolSize: 5,
      lineStyle: { width: 1.6, type: "dashed", color: MUTED_PALETTE[6] },
      itemStyle: { color: MUTED_PALETTE[6] },
      tooltip: { valueFormatter: (v: unknown) => fmtSigned(v) },
    }));
  }
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 40, right: lineSpec == null ? 40 : 72 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: fmtCorr,
    }),
    // With a right-axis line the legend's tail stays clear of the right-hand
    // axis name (centered on the axis) — the Debt charts' pattern.
    legend: {
      data: [...bars.map((b) => b.label), ...(lineSpec ? [lineSpec.label] : [])],
      right: lineSpec == null ? 64 : 112,
    },
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { ...axisLabel(c.textColor), interval: 0, rotate: 30 },
    },
    yAxis: yAxes,
    series,
  });
}

/** The US side of a market view vs its CN answer — the Macro page's token
 *  split (the CN-US spread panel's colors). */
function sideColor(side: MarketSeriesColor): string {
  return side === "us" ? CNUS_UST_COLOR : CNUS_CGB_COLOR;
}

/** The market daily chart of one view — the ONLY time chart of the market
 *  panel (it keeps the slider). */
export function buildMarketDailyOption(
  rows: MacroMarketDailyRow[],
  view: MarketViewSpec,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const dates = rows.map((r) => r.date);
  const usesRight = view.series.some((s) => s.kind === "bars2" || s.kind === "line2");
  const series = view.series.map((s, i): BarSeriesOption | LineSeriesOption => {
    // displayScale converts the STORED unit to the plotted one (yuan → 亿
    // shown = 1e-8); absent = plot the stored value as-is
    const scale = s.displayScale ?? 1;
    const data = rows.map((r) =>
      r[s.col] == null ? null : ((r[s.col] as number) * scale));
    const color = sideColor(s.color);
    const onRight = s.kind === "bars2" || s.kind === "line2";
    const tooltip = { valueFormatter: (v: unknown) => fmtSigned(v) };
    if (s.kind === "bars" || s.kind === "bars2") {
      return {
        type: "bar",
        name: s.label,
        yAxisIndex: onRight ? 1 : 0,
        data,
        barMaxWidth: 6,
        itemStyle: { color, opacity: 0.6 },
        tooltip,
        ...(i === 0 ? { markLine: zeroLine(c.axisLineColor) } : {}),
      };
    }
    return {
      ...line(s.label, data, {
        yAxisIndex: onRight ? 1 : 0,
        lineStyle: { width: i === 0 ? 1.8 : 1.4, color },
        itemStyle: { color },
        emphasis: { focus: "series" },
        tooltip,
      }),
      ...(i === 0 ? { markLine: zeroLine(c.axisLineColor) } : {}),
    };
  });
  const yAxes: NonNullable<EChartsOption["yAxis"]>[] = [
    {
      type: "value",
      scale: true,
      axisLabel: axisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
  ];
  if (usesRight) {
    yAxes.push({
      type: "value",
      scale: true,
      axisLabel: axisLabel(c.textColor),
      splitLine: { show: false },
    });
  }
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50, right: usesRight ? 72 : 40 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, { valueFormatter: (v: unknown) => fmtSigned(v) }),
    legend: { data: view.series.map((s) => s.label), right: 64 },
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: axisLabel(c.textColor),
    },
    yAxis: yAxes,
    series,
  });
}
