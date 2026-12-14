/**
 * entityBarsOption — the pure ECharts option of the Entity page's
 * composition bars: per BUCKET (a report date, or the quarter its reports
 * fall in — the page's granularity toggle) one stacked bar of an entity's
 * positions, each segment a SECURITY measured by its absolute size.
 *
 *   • The bar's height IS the measure — quantity (shares / units held) or
 *     value (quantity × the report-date close, CNY). Nothing is normalized:
 *     the y-axis is absolute and the bars compare across dates (the page's
 *     former 100% stacks re-normalized every bar to the stake sum).
 *   • One series (one color) per listed security on the WEIGHT-ORDERED blue
 *     ramp (darkest = the security's largest measure across the dates);
 *     everything beyond the Top control folds into one grey "Others" segment.
 *   • A position not listed / unknown on a date adds nothing (0) — the
 *     tooltip, built from the model rather than from these numbers, says
 *     which is which.
 *   • Every bar carries a TICK: a ✓ badge is drawn just above each ticked
 *     bar's real top, and unticked bars dim while any bar is ticked. The
 *     y-axis keeps ~12% headroom so the tallest badge stays inside the grid.
 *     The whole bar slot is the click target (an invisible column under the
 *     bar — TICK_HIT_SERIES — so a 2-pixel bar is as clickable as a tall one).
 */
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonGrid } from "@/theme/chart-palette";
import { fmtCompact } from "@/lib/series";
import { fmtDate } from "@/shared/datetime";
import type {
  BarSeriesOption,
  CustomSeriesOption,
  CustomSeriesRenderItem,
  EChartsOption,
  SeriesOption,
} from "echarts";
import {
  bucketTotal,
  OTHERS_SERIES,
  measureOf,
  type EntityBars,
  type EntityGranularity,
  type EntityMeasure,
} from "./entityModel";
import { buildEntityBarsTooltip } from "./entityBarsTooltip";

/** Tooltip caps the position rows to keep the card readable. */
export const ENTITY_TOOLTIP_MAX_ROWS = 14;

/** Series name of the ✓-badge overlay (excluded from the legend, silent). */
export const TICK_BADGE_SERIES = "__tick_badge__";

/** Series name of the invisible full-height column under each bar — the
 *  TICK hit area (excluded from the legend). */
export const TICK_HIT_SERIES = "__tick_hit__";

/** The y-axis's headroom above the tallest bar, for the ✓ badge. */
const AXIS_HEADROOM = 0.12;

/** The bar category gap, PINNED to ECharts' one-column default. Its default
 *  follows the number of bar columns (max(35 − 4 × columns, 15)%): the tick
 *  hit area below is a SECOND column, which would relax the gap from 31% to
 *  27% and widen every bar (measured 2026-12-06: 255.4 → 270 css px on a
 *  3-date axis). With barGap -100% the two columns then resolve to exactly
 *  the one-column width — the bars stay where they were. */
const BAR_CATEGORY_GAP = "31%";

export interface EntityBarsOptionArgs {
  mode: ThemeMode;
  bars: EntityBars;
  measure: EntityMeasure;
  /** What one bar holds — a quarter header lists its folded dates. */
  granularity: EntityGranularity;
  /** Codes with a series of their own, in series order. */
  listed: string[];
  /** The codes folded into "Others". */
  others: string[];
  labelByCode: Record<string, string>;
  colorByCode: Record<string, string>;
  /** Color of the fold. */
  othersColor: string;
  /** Indexes (into bars.bars) of the ticked bars. */
  tickedIdxs: number[];
}

export function buildEntityBarsOption(args: EntityBarsOptionArgs): EChartsOption {
  const { mode, bars, measure, granularity, listed, others, labelByCode, colorByCode, othersColor, tickedIdxs } = args;
  const c = axisColors(mode);
  const buckets = bars.bars;
  const tickedSet = new Set(tickedIdxs);
  const anyTicked = tickedIdxs.length > 0;
  // the bar's identity: an ISO report date, or a quarter ("2026-Q3") — the
  // tick formatter passes a quarter through fmtDate unchanged (not date-like)
  const labels = buckets.map((b) => b.key);
  // each bar's stack total — the bar top the ✓ badge sits above
  const totals = buckets.map((b) => bucketTotal(b, measure) ?? 0);

  // While at least one bar is ticked, the unticked dates dim so the ticked
  // bars stand out.
  const segment = (value: number, idx: number): number | { value: number; itemStyle: { opacity: number } } =>
    anyTicked && !tickedSet.has(idx) ? { value, itemStyle: { opacity: 0.25 } } : value;

  const series: SeriesOption[] = listed.map((code) =>
    ({
      name: labelByCode[code],
      type: "bar",
      stack: "composition",
      barCategoryGap: BAR_CATEGORY_GAP,
      data: buckets.map((b, idx) => segment(measureOf(b, code, measure) ?? 0, idx)),
      itemStyle: { color: colorByCode[code] },
      emphasis: {
        itemStyle: { shadowBlur: 6, shadowOffsetX: 0, shadowColor: "rgba(0,0,0,0.35)" },
      },
    }) as BarSeriesOption,
  );
  const othersSet = new Set(others);
  series.push({
    name: OTHERS_SERIES,
    type: "bar",
    stack: "composition",
    barCategoryGap: BAR_CATEGORY_GAP,
    data: buckets.map((b, idx) => {
      let value = 0;
      for (const code of othersSet) value += measureOf(b, code, measure) ?? 0;
      return segment(value, idx);
    }),
    itemStyle: { color: othersColor },
    emphasis: {
      itemStyle: { shadowBlur: 6, shadowOffsetX: 0, shadowColor: "rgba(0,0,0,0.35)" },
    },
  });

  // Tick hit area — an invisible column as tall as the tallest bar, exactly
  // under each stacked bar. A sparse report date draws a bar a couple of
  // pixels tall (Σ 750M on a 150B axis) — too small to click, and a click on
  // the empty plot did nothing. This column makes the whole bar slot the
  // target: it sits BEHIND the bars (z 1) and overlaps their slot
  // (barGap -100%), so a click over a drawn segment still reports that
  // segment — the same dataIndex either way.
  const tallest = Math.max(0, ...totals);
  series.push({
    name: TICK_HIT_SERIES,
    type: "bar",
    data: totals.map(() => tallest),
    barGap: "-100%",
    barCategoryGap: BAR_CATEGORY_GAP,
    itemStyle: { color: "transparent" },
    emphasis: { disabled: true },
    z: 1,
  } satisfies BarSeriesOption);

  // ✓-badge overlay — one badge floating just above every TICKED bar's top.
  // The series' data are the bar totals, so the badge tracks the real top
  // of each bar whatever the measure's scale. silent + clip:false: clicks
  // pass through to the bar segments, and a badge near the grid's top edge
  // is not cut off.
  const tickBadgeRenderItem: CustomSeriesRenderItem = (params, api) => {
    if (!tickedSet.has(params.dataIndex)) return undefined;
    const top = api.coord([params.dataIndex, totals[params.dataIndex] ?? 0]);
    const x = top[0];
    const y = top[1] - 9;
    return {
      type: "group",
      children: [
        {
          type: "circle",
          shape: { cx: x, cy: y, r: 8 },
          style: { fill: c.textColor, stroke: c.tooltipBg, lineWidth: 1.5 },
        },
        {
          type: "text",
          style: {
            text: "✓",
            x,
            y,
            textAlign: "center",
            textVerticalAlign: "middle",
            fill: c.tooltipBg,
            font: "bold 11px sans-serif",
          },
        },
      ],
    };
  };
  series.push({
    type: "custom",
    name: TICK_BADGE_SERIES,
    renderItem: tickBadgeRenderItem,
    data: totals,
    silent: true,
    clip: false,
    z: 50,
    tooltip: { show: false },
  } satisfies CustomSeriesOption);

  return baseChartOption(mode, {
    tooltip: commonTooltip(mode, {
      axisPointer: { type: "shadow" },
      ...buildEntityBarsTooltip({
        buckets,
        measure,
        granularity,
        listed,
        others,
        labelByCode,
        colorByCode,
        othersColor,
        maxRows: ENTITY_TOOLTIP_MAX_ROWS,
      }),
      confine: true,
    }),
    legend: {
      type: "scroll",
      // Pin legend entries to the composition series — keeps the ✓-badge
      // custom overlay series out of the legend.
      data: [
        ...listed.map((code) => labelByCode[code]),
        ...(others.length > 0 ? [OTHERS_SERIES] : []),
      ],
      top: 0,
      left: "center",
      textStyle: { fontSize: 9 },
      itemWidth: 10,
      itemHeight: 6,
      itemGap: 10,
    },
    grid: commonGrid({ left: 64, right: 12, top: 46, bottom: 46 }),
    xAxis: {
      type: "category",
      data: labels,
      // Tick labels render the shared display format (fmtDate, "2026-Nov-21")
      // — the category data stays ISO. Auto interval (no `interval: 0`):
      // report dates are staggered across sources and an entity easily spans
      // dozens of them, so every label would overlap — ECharts' auto
      // interval is rotation-aware and thins the 45° ticks to what fits
      // (the exact date is on the tooltip, the ticked table and the ✓
      // badge's date header).
      axisLabel: { color: c.textColor, fontSize: 10, rotate: 45, formatter: (v: string) => fmtDate(v) },
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      name: measure === "value" ? "CNY" : "shares / units",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      nameGap: 16,
      min: 0,
      // headroom above the tallest stack for the ✓ badge
      max: (v: { min: number; max: number }) => (v.max > 0 ? v.max * (1 + AXIS_HEADROOM) : undefined),
      axisLabel: {
        color: c.textColor,
        fontSize: 10,
        formatter: (v: number) => fmtCompact(v),
      },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series,
  });
}
