/**
 * Shared option builder for the Macro page's US-region panels. All panels share
 * the same x-axis (date), zoom-aware tick labels — the tick granularity
 * comes in from useDateTickGranularity: month / quarter / year, whichever
 * is densest for the visible time-slider window at the measured width, so
 * the labels never overlap (see shared/charts/dateTicks) — and a connected
 * group for cross-chart tooltip sync (the Debt page's behaviour). The
 * option preamble (background / animation / legend / tooltip / grid) comes
 * from the shared base-chart kit.
 */
import React from "react";
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { axisColors, commonDataZoom, commonLegend, commonGrid } from "@/theme/chart-palette";
import { baseChartOption, commonTooltip, type BaseChartOptionOverrides } from "@/shared/charts/base-chart";
import { dateTickFilter, type DateTickGranularity } from "@/shared/charts/dateTicks";
import { fmtDate } from "@/shared/datetime";
import { fmtNum } from "@/lib/series";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";

export type AxisColors = ReturnType<typeof axisColors>;

/** The page's echarts.connect group — every US macro chart passes it, so
 *  the crosshair and the zoom window stay shared across panels. */
export const USMACRO_CHART_GROUP = "usmacro";

/** Delegate to the shared axis-color resolver (single source of truth). */
export function getAxisColors(mode: ThemeMode): AxisColors {
  return axisColors(mode);
}

/**
 * Build the common x-axis + grid + tooltip base option shared by the three
 * US macro panels. Rebased on the shared kit's `baseChartOption` so the
 * preamble (transparent background, animations off, legend / tooltip / grid
 * fragment slots) is the single app-wide one; the zoom-aware date x-axis,
 * group-linked axisPointer stay family-specific.
 */
export function buildBaseOption(
  dates: string[],
  mode: ThemeMode,
  /** Tick granularity from useDateTickGranularity — month / quarter / year
   *  for the visible time-slider window at the measured chart width. */
  tickGranularity: DateTickGranularity,
  extra: BaseChartOptionOverrides = {},
  /** Tooltip value formatter — override when the series data is already
   *  transformed (e.g. % change numbers in the pct-base mode render
   *  "x.xx%", not the raw number). */
  fmtValue: (v: number) => string = fmtNum,
): EChartsOption {
  const c = getAxisColors(mode);
  const dateTicks = dateTickFilter(dates, tickGranularity);

  return baseChartOption(mode, {
    grid: commonGrid({
      left: 64,
      right: 32,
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
        for (const p of arr) {
          if (p.value == null) continue;
          if (Array.isArray(p.value) && p.value.length === 0) continue;
          if (!Array.isArray(p.value) && Number.isNaN(p.value as number)) continue;
          const v = Array.isArray(p.value) ? p.value[p.value.length - 1] : p.value;
          const vstr = typeof v === "number" ? fmtValue(v) : String(v ?? "");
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
    yAxis: {
      type: "value",
      scale: true,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 10 },
      splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.5 } },
    },
    legend: commonLegend(mode, { left: "right", itemWidth: 14, itemHeight: 8 }),
    dataZoom: commonDataZoom(),
    ...extra,
  });
}
