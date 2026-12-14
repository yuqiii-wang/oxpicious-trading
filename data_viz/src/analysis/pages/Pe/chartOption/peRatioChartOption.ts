/**
 * ECharts option builders for the PE-ratio-vs-benchmark card — the main
 * ratio plot (pe / benchmark pe, with the "= benchmark" reference line
 * at 1.0) and the benchmark PE footer plot (the benchmark's own daily
 * PE level over the SAME shared window).
 *
 * data_viz/shared/types PeRatioRow is the one row shape for both plots:
 * one row per benchmark date carrying peRatio + benchmarkPe — the two
 * plots are two columns of the SAME axis, which is what makes the
 * in-card shared-window broadcast meaningful (drag the main plot's
 * slider → the footer's window follows; hover one → the other's
 * crosshair shows its own value).
 *
 * Colors come from the unified palette: the ratio is the muted blue, the
 * benchmark PE level rides the house PE color (tableau pink — the same
 * pink the baseline panels draw the PE curve with, so the footer reads
 * as "the PE series itself").
 */
import type { EChartsOption } from "echarts";
import type { PeRatioRow } from "@shared/types";
import {
  MUTED_PALETTE,
  PE_COLOR,
  axisColors,
  commonDataZoom,
  commonGrid,
  commonTooltip,
} from "@/theme/chart-palette";
import { baseChartOption } from "@/shared/charts/base-chart";
import type { ThemeMode } from "@/store/filters";

/** Dense-line perf contract (time-slider-dev): lttb sampling + no
 *  per-segment hit-testing on ~1.7k-point category lines. */
function lineSeries(name: string, data: Array<number | null>, color: string) {
  return {
    name,
    type: "line" as const,
    data,
    showSymbol: false,
    sampling: "lttb" as const,
    triggerLineEvent: false,
    lineStyle: { width: 1.5, color },
    itemStyle: { color },
  };
}

/** The main plot: the code's PE ratio vs the benchmark (analysis.pe_ratio).
 *  Carries the ONLY zoom slider of the card (the footer follows through
 *  the shared broadcast). */
export function buildPeRatioOption(
  rows: PeRatioRow[],
  benchmarkLabel: string,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  return baseChartOption(mode, {
    legend: null,
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: number) =>
        v == null || !Number.isFinite(v) ? "—" : v.toFixed(3),
    }),
    xAxis: {
      type: "category",
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      {
        ...lineSeries(
          `PE / ${benchmarkLabel}`,
          rows.map((r) => r.peRatio),
          MUTED_PALETTE[0],
        ),
        // The "= benchmark" reference: a ratio of 1.0 values the
        // security exactly in line with the benchmark index.
        markLine: {
          symbol: "none",
          silent: true,
          lineStyle: { color: c.axisLineColor, type: "dashed", width: 1 },
          label: {
            formatter: `= ${benchmarkLabel}`,
            position: "insideEndTop",
            fontSize: 9,
            color: c.textColor,
          },
          data: [{ yAxis: 1 }],
        },
      },
    ],
  });
}

/** The footer plot: the benchmark's own daily PE level (the ratio's
 *  denominator) — the slider-less sibling of the card's shared window
 *  (the caller strips the zoom slider entry). */
export function buildBenchmarkPeOption(
  rows: PeRatioRow[],
  benchmarkLabel: string,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  return baseChartOption(mode, {
    legend: null,
    grid: commonGrid({ bottom: 34 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: number) =>
        v == null || !Number.isFinite(v) ? "—" : v.toFixed(2),
    }),
    xAxis: {
      type: "category",
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      name: "PE",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      lineSeries(
        `${benchmarkLabel} PE`,
        rows.map((r) => r.benchmarkPe),
        PE_COLOR,
      ),
    ],
  });
}
