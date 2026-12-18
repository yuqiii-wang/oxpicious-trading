/**
 * The gauge time-series chart option — ONE metric's daily line over the
 * window with its reference marks (the balance point + the
 * classification thresholds from the metric registry).
 *
 * nature: time series of a history-stat-like ratio; bounded metrics
 * (retracement / var share) keep fixed bounds, never auto-scale.
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonDataZoom, commonGrid } from "@/theme/chart-palette";
import type { RiseFallDailyRow } from "@shared/types";
import type { GaugeMetricDef } from "../constants";

export function buildRiseFallGaugeChartOption(
  rows: RiseFallDailyRow[],
  metric: GaugeMetricDef,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const values = rows.map(
    (r) => r[metric.key as keyof RiseFallDailyRow] as number | null,
  );
  const series: EChartsOption["series"] = [
    {
      name: metric.label,
      type: "line",
      data: values,
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.4 },
      markLine: metric.marks.length
        ? {
            silent: true,
            symbol: "none",
            label: {
              position: "insideEndTop",
              fontSize: 9,
              color: c.textColor,
            },
            lineStyle: { type: "dashed", width: 1, opacity: 0.6 },
            data: metric.marks.map((m) => ({
              yAxis: m.y,
              label: { formatter: m.label },
            })),
          }
        : undefined,
    },
  ];

  return baseChartOption(mode, {
    legend: null,
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode),
    xAxis: {
      type: "category",
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      ...(metric.yBounds ? { min: metric.yBounds[0], max: metric.yBounds[1] } : {}),
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series,
  });
}
