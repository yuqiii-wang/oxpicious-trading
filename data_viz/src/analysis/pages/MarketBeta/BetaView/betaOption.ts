/**
 * Option builders for the Beta & Excess view (pure functions — complete
 * ECharts options over the base-chart preamble per ui-charts).
 *
 *   buildBetaExcessOption — industry composite vs benchmark, rebased to 100
 *     at the visible window start, with an "Excess" display mode that plots
 *     the rebased DIFFERENCE (pp) instead of the levels.
 *   buildRollingBetaOption — the server-computed windowed OLS beta (+
 *     optional rolling correlation on a second axis) per industry, with a
 *     β = 1 reference line.
 *   buildBetaScatterOption — daily-return scatter (benchmark × industry)
 *     + the full-window OLS fit line.
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { MarketBetaBetaRow } from "@shared/types";
import {
  axisColors,
  commonLegend,
  commonGrid,
  commonDataZoom,
  MUTED_PALETTE,
} from "@/theme/chart-palette";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";

/** One industry's beta series prepared for plotting. */
export interface BetaSeriesData {
  industry_id: string;
  label: string;
  rows: MarketBetaBetaRow[];
}

export type BetaDisplayMode = "rebased" | "excess";
export type BetaWindow = "60" | "120" | "252";

const WINDOW_FIELD: Record<BetaWindow, "beta_60" | "beta_120" | "beta_252"> = {
  "60": "beta_60",
  "120": "beta_120",
  "252": "beta_252",
};
const CORR_FIELD: Record<BetaWindow, "corr_60" | "corr_120" | "corr_252"> = {
  "60": "corr_60",
  "120": "corr_120",
  "252": "corr_252",
};

/**
 * Build the rebased / excess chart. `visible` = the dataZoom window as
 * [startIndex, endIndex] into the UNION date axis — both series families
 * rebase at their first row at-or-after startIndex so the curves compare
 * performance over the VISIBLE window (the page-wide idiom).
 */
export function buildBetaExcessOption(
  series: BetaSeriesData[],
  visible: { start: number; end: number },
  displayMode: BetaDisplayMode,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  // Union date axis (sorted) across every series.
  const dateSet = new Set<string>();
  for (const s of series) for (const r of s.rows) dateSet.add(r.date);
  const dates = Array.from(dateSet).sort();
  const startIdx = Math.max(0, Math.min(dates.length - 1, Math.floor(visible.start)));
  const endIdx = Math.max(startIdx, Math.min(dates.length - 1, Math.ceil(visible.end)));

  const closeSeries: EChartsOption["series"] = [];
  const legendData: string[] = [];
  const colors = [...MUTED_PALETTE];

  // Benchmark line — taken from the longest series' benchmark_close (all
  // series share the benchmark; spans differ per industry's history).
  const benchSource = series.reduce(
    (best, s) => (s.rows.length > best.rows.length ? s : best),
    series[0],
  );
  if (benchSource) {
    const base = firstVisibleClose(benchSource.rows, dates[startIdx]);
    const benchData = alignedRebased(
      benchSource.rows, dates, startIdx, endIdx, base, "benchmark_close",
    );
    if (displayMode === "excess") {
      legendData.push("Benchmark (rebased)");
      closeSeries.push({
        name: "Benchmark (rebased)",
        type: "line",
        showSymbol: false,
        lineStyle: { width: 1.5, color: c.axisLineColor },
        itemStyle: { color: c.axisLineColor },
        data: benchData,
      });
    } else {
      legendData.push("Benchmark");
      closeSeries.push({
        name: "Benchmark",
        type: "line",
        showSymbol: false,
        lineStyle: { width: 1.5, color: c.axisLineColor },
        itemStyle: { color: c.axisLineColor },
        data: benchData,
      });
    }
  }

  series.forEach((s, i) => {
    const color = colors[i % colors.length];
    const base = firstVisibleClose(s.rows, dates[startIdx]);
    const industryData = alignedRebased(s.rows, dates, startIdx, endIdx, base, "industry_close");
    if (displayMode === "excess") {
      // Excess = industry rebased − benchmark rebased (percentage points).
      const benchMap = new Map(
        (alignedRebased(benchSource?.rows ?? [], dates, startIdx, endIdx,
          benchSource ? firstVisibleClose(benchSource.rows, dates[startIdx]) : null,
          "benchmark_close") as Array<[string, number | null]>),
      );
      const excessData = (industryData as Array<[string, number | null]>).map(
        ([d, v]) => {
          const b = benchMap.get(d);
          return [d, v != null && b != null ? round4(v - b) : null] as [string, number | null];
        },
      );
      legendData.push(`${s.label} excess`);
      closeSeries.push({
        name: `${s.label} excess`,
        type: "line",
        showSymbol: false,
        lineStyle: { width: 1.6, color },
        itemStyle: { color },
        data: excessData,
      });
    } else {
      legendData.push(s.label);
      closeSeries.push({
        name: s.label,
        type: "line",
        showSymbol: false,
        lineStyle: { width: 1.6, color },
        itemStyle: { color },
        data: industryData,
      });
    }
  });

  return baseChartOption(mode, {
    legend: commonLegend(mode, { data: legendData }),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? `${v.toFixed(2)}${displayMode === "excess" ? " pp" : ""}` : "-",
    }),
    grid: commonGrid({ bottom: 70 }),
    dataZoom: commonDataZoom(),
    xAxis: {
      type: "category",
      data: dates.slice(startIdx, endIdx + 1),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      ...(displayMode === "excess"
        ? {
            markLine: {
              silent: true,
              symbol: "none",
              lineStyle: { color: c.axisLineColor, type: "dashed", opacity: 0.7 },
              label: { show: false },
              data: [{ yAxis: 0 }],
            },
          }
        : {}),
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        formatter: (v: number) => v.toFixed(0),
      },
      splitLine: { lineStyle: { color: c.splitLineColor, opacity: 0.4 } },
    },
    series: closeSeries,
  });
}

/**
 * Build the rolling-beta chart: one β line per industry for the selected
 * window + a β = 1 reference; when `showCorr`, the rolling correlation rides
 * a second y-axis (dashed, same color per industry).
 */
export function buildRollingBetaOption(
  series: BetaSeriesData[],
  windowKey: BetaWindow,
  showCorr: boolean,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const dateSet = new Set<string>();
  for (const s of series) for (const r of s.rows) dateSet.add(r.date);
  const dates = Array.from(dateSet).sort();
  const betaField = WINDOW_FIELD[windowKey];
  const corrField = CORR_FIELD[windowKey];

  const betaSeries: EChartsOption["series"] = [];
  const corrSeries: EChartsOption["series"] = [];
  const legendData: string[] = [];
  const colors = [...MUTED_PALETTE];

  series.forEach((s, i) => {
    const color = colors[i % colors.length];
    const byDate = new Map(s.rows.map((r) => [r.date, r] as const));
    const betaData = dates.map((d) => {
      const v = byDate.get(d)?.[betaField];
      return [d, v ?? null] as [string, number | null];
    });
    legendData.push(`${s.label} β`);
    betaSeries.push({
      name: `${s.label} β`,
      type: "line",
      showSymbol: false,
      lineStyle: { width: 1.6, color },
      itemStyle: { color },
      data: betaData,
    });
    if (showCorr) {
      const corrData = dates.map((d) => {
        const v = byDate.get(d)?.[corrField];
        return [d, v ?? null] as [string, number | null];
      });
      legendData.push(`${s.label} ρ`);
      corrSeries.push({
        name: `${s.label} ρ`,
        type: "line",
        yAxisIndex: 1,
        showSymbol: false,
        lineStyle: { width: 1.2, color, type: "dashed", opacity: 0.8 },
        itemStyle: { color },
        data: corrData,
      });
    }
  });

  return baseChartOption(mode, {
    legend: commonLegend(mode, { data: legendData }),
    tooltip: commonTooltip(mode),
    grid: commonGrid({ bottom: 70 }),
    dataZoom: commonDataZoom(),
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
        name: `β (${windowKey}d)`,
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => v.toFixed(1) },
        splitLine: { lineStyle: { color: c.splitLineColor, opacity: 0.4 } },
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: c.axisLineColor, type: "dashed", opacity: 0.7 },
          label: { formatter: "β = 1", color: c.textColor, fontSize: 9 },
          data: [{ yAxis: 1 }],
        },
      },
      ...(showCorr
        ? [{
            type: "value" as const,
            min: -1,
            max: 1,
            name: "ρ",
            nameTextStyle: { color: c.textColor, fontSize: 9 },
            axisLabel: { color: c.textColor, fontSize: 9 },
            splitLine: { show: false },
          }]
        : []),
    ],
    series: [...betaSeries, ...corrSeries],
  });
}

/** One aligned daily-return pair for the scatter. */
export interface BetaScatterPoint {
  date: string;
  bench_return: number;
  industry_return: number;
}

/**
 * Build the return scatter + OLS fit line for ONE (industry, benchmark)
 * pair. Points are strided (every `stride`-th pair) to keep the canvas
 * light on long histories; the fit line spans the observed benchmark range.
 */
export function buildBetaScatterOption(
  points: BetaScatterPoint[],
  fit: { beta: number | null; alpha_daily: number | null; r_squared: number | null },
  stride: number,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const color = MUTED_PALETTE[0];
  const sampled = points.filter((_, i) => i % stride === 0);
  const scatterData = sampled.map((p) => [p.bench_return * 100, p.industry_return * 100]);

  const series: EChartsOption["series"] = [
    {
      name: "daily returns",
      type: "scatter",
      symbolSize: 4,
      itemStyle: { color, opacity: 0.45 },
      data: scatterData,
    },
  ];

  if (fit.beta != null && fit.alpha_daily != null && points.length > 0) {
    const xs = points.map((p) => p.bench_return);
    const xmin = Math.min(...xs) * 100;
    const xmax = Math.max(...xs) * 100;
    series.push({
      name: `fit (β=${fit.beta.toFixed(2)})`,
      type: "line",
      showSymbol: false,
      lineStyle: { width: 2, color: MUTED_PALETTE[1] },
      itemStyle: { color: MUTED_PALETTE[1] },
      tooltip: { show: false },
      data: [
        [xmin, fit.beta * xmin + fit.alpha_daily * 100],
        [xmax, fit.beta * xmax + fit.alpha_daily * 100],
      ],
    });
  }

  return baseChartOption(mode, {
    legend: null,
    tooltip: commonTooltip(mode, {
      trigger: "item",
      axisPointer: undefined,
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? `${v.toFixed(2)}%` : "-",
    }),
    grid: commonGrid(),
    xAxis: {
      type: "value",
      name: "benchmark daily return (%)",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => v.toFixed(1) },
      splitLine: { lineStyle: { color: c.splitLineColor, opacity: 0.4 } },
    },
    yAxis: {
      type: "value",
      name: "industry daily return (%)",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => v.toFixed(1) },
      splitLine: { lineStyle: { color: c.splitLineColor, opacity: 0.4 } },
    },
    series,
  });
}

// ---- helpers -------------------------------------------------------------

/** The series' first close at-or-after `fromDate` (the visible-window
 *  rebase base; null when the series starts after the window). */
function firstVisibleClose(
  rows: MarketBetaBetaRow[],
  fromDate: string,
): number | null {
  for (const r of rows) {
    if (r.date >= fromDate && r.industry_close != null) return r.industry_close;
  }
  return null;
}

/** Align + rebase one close column onto the union date axis, rebasing at
 *  the first visible row. Returns [date, value] pairs for the visible slice. */
function alignedRebased(
  rows: MarketBetaBetaRow[],
  dates: string[],
  startIdx: number,
  endIdx: number,
  base: number | null,
  field: "industry_close" | "benchmark_close",
): Array<[string, number | null]> {
  const byDate = new Map(rows.map((r) => [r.date, r] as const));
  const out: Array<[string, number | null]> = [];
  for (let i = startIdx; i <= endIdx; i++) {
    const d = dates[i];
    const v = byDate.get(d)?.[field];
    out.push([
      d,
      base != null && v != null && base !== 0 ? round4(100 * (v / base)) : null,
    ]);
  }
  return out;
}

function round4(v: number): number {
  return Math.round(v * 10000) / 10000;
}
