/**
 * industryCurveOption — the pure ECharts option builder for
 * IndustryCurveChart: ONE line, an industry's composite close
 * (stats.industry_basic_stats 'all'-slice mean_close — the member
 * indices' mean close rebased to 100 at history start), over the
 * composite's own trading dates.
 *
 * The single-curve counterpart of src/ui/OhlcChart/industryTrendOption
 * (one line per member index): same axis and zoom conventions, no legend —
 * the card title names the only series.
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { IndustryCurveRow } from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  PALETTE_HI,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import { fmtMonth } from "@/shared/datetime/display";

export const INDUSTRY_CURVE_SERIES = "Industry composite";

/** A composite level with two decimals and thousands separators — the
 *  tooltip value and the crosshair's axis label share it. */
function fmtLevel(v: number | string | null | undefined): string {
  const n = Number(v);
  return Number.isFinite(n)
    ? n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : "—";
}

export function buildIndustryCurveOption(
  rows: readonly IndustryCurveRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  return baseChartOption(mode, {
    legend: null,
    // top: 14 — no legend row above the plot (the default 32 reserves it).
    grid: commonGrid({ left: 56, right: 24, bottom: 50, top: 14 }),
    dataZoom: commonDataZoom(),
    // Default themed axis tooltip (date header + series + level).
    tooltip: commonTooltip(mode, {
      valueFormatter: (v) => fmtLevel(v as number),
    }),
    xAxis: {
      type: "category",
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        formatter: (v: string) => fmtMonth(v),
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      name: "Composite",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLine: { lineStyle: { color: c.axisLineColor } },
      // Thousands-separated integers — NOT fmtNum(v, 0): its trailing-zero
      // strip turns "100" into "1".
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        formatter: (v: number) => Math.round(v).toLocaleString("en-US"),
      },
      // The crosshair's y label — unrounded by default (132.96296296296296).
      axisPointer: {
        label: { formatter: (p: { value: number | string }) => fmtLevel(p.value) },
      },
      scale: true,
      splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.4 } },
    },
    series: [
      {
        name: INDUSTRY_CURVE_SERIES,
        type: "line",
        data: rows.map((r) => r.mean_close),
        showSymbol: false,
        lineStyle: { width: 1.5, color: PALETTE_HI },
        itemStyle: { color: PALETTE_HI },
      },
    ],
  });
}
