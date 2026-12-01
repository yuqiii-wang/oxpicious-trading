/**
 * Shared option builder for the Macro panels. All panels share the same
 * x-axis (date), zoom-aware tick labels — the tick granularity comes in
 * from useDateTickGranularity: month / quarter / year, whichever is densest
 * for the visible time-slider window at the measured width, so the labels
 * never overlap (see shared/charts/dateTicks) — and a connected group for
 * cross-chart tooltip sync (the debt page's sharex behaviour). The option
 * preamble (background / animation / legend / tooltip / grid) comes from
 * the shared base-chart kit; the date x-axis stays family-specific and the
 * y-axes are the caller's: the metal panels ride the twin CNY (SGE) left /
 * USD (COMEX) right axes (the two quote units never share a scale), the
 * energy / crypto panels a single USD axis.
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { axisColors, commonDataZoom, commonLegend, commonGrid } from "@/theme/chart-palette";
import { baseChartOption, commonTooltip, type BaseChartOptionOverrides } from "@/shared/charts/base-chart";
import { dateTickFilter, type DateTickGranularity } from "@/shared/charts/dateTicks";
import { fmtDate } from "@/shared/datetime";

export type AxisColors = ReturnType<typeof axisColors>;

/** Delegate to the shared axis-color resolver (single source of truth). */
export function getAxisColors(mode: ThemeMode): AxisColors {
  return axisColors(mode);
}

/** One y-axis: its title and whether it carries the dashed split lines
 *  (the left axis of a twin pair does; further axes keep the plot clean). */
export interface MacroAxisSpec {
  name: string;
  splitLine: boolean;
}

/** The metal panels' twin axes: SGE onshore CNY left, offshore USD right. */
export const MACRO_TWIN_AXES: MacroAxisSpec[] = [
  { name: "CNY (SGE)", splitLine: true },
  { name: "USD (COMEX)", splitLine: false },
];

/** Single-quote-unit axis (energy / crypto panels — USD sources). */
export function macroSingleAxis(name = "USD"): MacroAxisSpec[] {
  return [{ name, splitLine: true }];
}

function yAxisOption(spec: MacroAxisSpec, c: AxisColors) {
  return {
    type: "value",
    scale: true,
    name: spec.name,
    nameLocation: "middle",
    nameGap: 50,
    nameTextStyle: { color: c.textColor, fontSize: 10 },
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisLabel: { color: c.textColor, fontSize: 10 },
    splitLine: spec.splitLine
      ? { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.5 } }
      : { show: false },
  };
}

/**
 * Build the common x-axis + y-axes + grid + tooltip base option shared by
 * the macro panels. The y-axes come in from the caller (MACRO_TWIN_AXES
 * for the metal panels, macroSingleAxis() for energy / crypto).
 */
export function buildBaseOption(
  dates: string[],
  mode: ThemeMode,
  /** Tick granularity from useDateTickGranularity — month / quarter / year
   *  for the visible time-slider window at the measured chart width. */
  tickGranularity: DateTickGranularity,
  extra: BaseChartOptionOverrides = {},
  yAxes: MacroAxisSpec[] = MACRO_TWIN_AXES,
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
    tooltip: commonTooltip(mode),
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
    yAxis: yAxes.map((spec) => yAxisOption(spec, c)),
    legend: commonLegend(mode, { left: "right", itemWidth: 14, itemHeight: 8 }),
    dataZoom: commonDataZoom(),
    ...extra,
  });
}
