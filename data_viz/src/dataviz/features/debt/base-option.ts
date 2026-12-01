/**
 * Shared option builder for the Debt panels. All four panels share
 * the same x-axis (date), zoom-aware tick labels — the tick granularity
 * comes in from useDateTickGranularity: month / quarter / year, whichever
 * is densest for the visible time-slider window at the measured width, so
 * the labels never overlap (see shared/charts/dateTicks) — and a connected
 * group for cross-chart tooltip sync (matching the matplotlib sharex=True
 * behaviour in the builds/bond pipeline). The option preamble (background /
 * animation / legend / tooltip / grid) comes from the shared base-chart kit.
 */
import React from "react";
import type { EChartsOption, SeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { axisColors, MUTED_PALETTE, commonDataZoom, commonLegend, commonGrid } from "@/theme/chart-palette";
import { baseChartOption, commonTooltip, type BaseChartOptionOverrides } from "@/shared/charts/base-chart";
import { dateTickFilter, type DateTickGranularity } from "@/shared/charts/dateTicks";
import { fmtDate } from "@/shared/datetime";
import { fmtNum } from "@/lib/series";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";

export type AxisColors = ReturnType<typeof axisColors>;

/** The page's echarts.connect group — every debt chart (incl. both plots of
 *  the merged yield-curve card) passes it, so the crosshair and the zoom
 *  window stay shared across panels. */
export const DEBT_CHART_GROUP = "debt";

/** Delegate to the shared axis-color resolver (single source of truth). */
export function getAxisColors(mode: ThemeMode): AxisColors {
  return axisColors(mode);
}

/**
 * Build the common x-axis + grid + tooltip + dataset base option shared by
 * all four debt panels. Rebased on the shared kit's
 * `baseChartOption` so the preamble (transparent background, animations off,
 * legend / tooltip / grid fragment slots) is the single app-wide one; the
 * zoom-aware date x-axis, twin y-axes, group-linked axisPointer and the
 * markerMap tooltip stay family-specific.
 *
 * If `markerMap` is provided, PBoC operation info (outright repo / MLF) is
 * shown in the tooltip on hover instead of dense vertical markLines.
 */
export function buildBaseOption(
  dates: string[],
  mode: ThemeMode,
  /** Tick granularity from useDateTickGranularity — month / quarter / year
   *  for the visible time-slider window at the measured chart width. */
  tickGranularity: DateTickGranularity,
  extra: BaseChartOptionOverrides = {},
  markerMap?: Map<string, string[]>,
): EChartsOption {
  const c = getAxisColors(mode);
  const dateTicks = dateTickFilter(dates, tickGranularity);

  return baseChartOption(mode, {
    grid: commonGrid({
      left: 64,
      right: 64,
      top: 28,
      bottom: 56,
    }),
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as Array<{
          axisValue?: string;
          marker?: string;
          seriesName?: string;
          value?: number | Array<number | string>;
        }>;
        if (arr.length === 0) return "";
        const dateStr = (arr[0].axisValue as string) || "";
        const children: React.ReactNode[] = [
          tooltipComponents.Header({ children: fmtDate(dateStr), style: { marginBottom: 4 } }),
        ];
        const markerInfo = markerMap?.get(dateStr);
        if (markerInfo && markerInfo.length > 0) {
          children.push(
            React.createElement("div", {
              style: { fontSize: 10, marginBottom: 4, color: MUTED_PALETTE[1] },
            }, markerInfo.map((info, i) => [i > 0 ? React.createElement("br") : null, info])),
          );
        }
        for (const p of arr) {
          if (p.value == null) continue;
          if (Array.isArray(p.value) && p.value.length === 0) continue;
          if (!Array.isArray(p.value) && Number.isNaN(p.value as number)) continue;
          const v = Array.isArray(p.value) ? p.value[p.value.length - 1] : p.value;
          const vstr = typeof v === "number" ? fmtNum(v) : String(v ?? "");
          children.push(
            tooltipComponents.Row({
              children: [
                p.marker ?? "",
                ` ${p.seriesName ?? ""}: `,
                tooltipComponents.Bold({ children: vstr }),
              ],
            }),
          );
        }
        return renderReactElement(React.createElement(React.Fragment, null, children));
      },
    }),
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { alignWithLabel: true },
      axisLabel: {
        color: c.textColor,
        fontSize: 10,
        interval: (_idx: number, value: string) => dateTicks.has(value),
        formatter: (v: string) => fmtDate(v),
        rotate: 0,
      },
      splitLine: { show: false },
    },
    yAxis: [
      {
        type: "value",
        scale: true,
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: { color: c.textColor, fontSize: 10 },
        splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.5 } },
      },
      {
        type: "value",
        scale: true,
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: { color: c.textColor, fontSize: 10 },
        splitLine: { show: false },
      },
    ],
    legend: commonLegend(mode, { left: "right", itemWidth: 14, itemHeight: 8 }),
    dataZoom: commonDataZoom(),
    ...extra,
  });
}

/**
 * Build markLine series entries for outright-repo + MLF announcement dates.
 * Same colour convention as the builds/bond pipeline: orange = MLF, red = outright.
 *
 * Each markLine entry is a single-element array `[{xAxis: date}]` which ECharts
 * interprets as one vertical line at that x value.
 */
export function buildMarkerMarkLines(
  markers: Array<{ date: string; type: "outright_repo" | "MLF" }>,
): SeriesOption[] {
  if (markers.length === 0) return [];
  const MLF_COLOR = MUTED_PALETTE[1]; // muted orange
  const OUTRIGHT_COLOR = MUTED_PALETTE[3]; // muted red
  const mlfData = markers
    .filter((m) => m.type === "MLF")
    .map((m) => ({ xAxis: m.date }));
  const outrightData = markers
    .filter((m) => m.type === "outright_repo")
    .map((m) => ({ xAxis: m.date }));

  const series: SeriesOption[] = [];
  if (mlfData.length > 0) {
    series.push({
      type: "line",
      name: "MLF date",
      data: [],
      markLine: {
        symbol: ["none", "none"],
        silent: true,
        animation: false,
        lineStyle: { color: MLF_COLOR, type: "dashed", width: 1, opacity: 0.55 },
        data: mlfData,
      },
    });
  }
  if (outrightData.length > 0) {
    series.push({
      type: "line",
      name: "Outright repo date",
      data: [],
      markLine: {
        symbol: ["none", "none"],
        silent: true,
        animation: false,
        lineStyle: { color: OUTRIGHT_COLOR, type: "dashed", width: 1, opacity: 0.55 },
        data: outrightData,
      },
    });
  }
  return series;
}
