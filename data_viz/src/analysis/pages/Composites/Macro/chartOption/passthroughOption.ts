/**
 * Overnight pass-through options (隔夜外盘传导) — the three TIME builders
 * over one index's analysis.macro_overnight_passthrough rows:
 *
 *   buildOvernightOption  the overnight S&P 500 move (bars, right axis)
 *                         against the index open gap (line) — the panel's
 *                         slider chart, the only one that keeps the
 *                         commonDataZoom time slider
 *   buildRollingOption    the rolling corr of the picked response over the
 *                         picked window, with its expanding and
 *                         calendar-year lines — no slider of its own (the
 *                         page strips it, the broadcast carries it)
 *   buildYearOption       the calendar-year corr (open gap / day return,
 *                         bars) with the expanding day-return corr (line)
 *                         — a static bar chart, outside the sync group
 *
 * The transmission chain's other charts live in their own builders over
 * the chain views: channelsOption (which channel carries it), statesOption
 * (the CN-side state) and bandsOption (the size bands + the next day).
 *
 * Every correlation is the table's stored value — nothing is derived
 * here. POSITIVE pass-through = the index followed the overnight move.
 */
import type { BarSeriesOption, EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MA120_COLOR,
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { MacroOvernightPassthroughRow } from "@shared/types";
import {
  PASSTHROUGH_RESPONSES,
  fmtCorr,
  fmtSigned,
  passthroughExpandingColumn,
  passthroughRollingColumn,
  passthroughYtdColumn,
  type PassthroughResponse,
  type PassthroughWindow,
} from "../constants";

export const OVERNIGHT_SPX_SERIES = "S&P 500 overnight (log %)";
export const OVERNIGHT_GAP_SERIES = "Open gap (log %)";
export const ROLLING_SERIES = "Rolling corr";
export const EXPANDING_SERIES = "Expanding corr";
export const YTD_SERIES = "Calendar-year corr";
export const YEAR_GAP_SERIES = "Open gap corr (YTD)";
export const YEAR_CLOSE_SERIES = "Day return corr (YTD)";
export const YEAR_EXPANDING_SERIES = "Expanding day-return corr";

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

/** The regime-flip marker: a silent zero line on a correlation axis. */
function zeroLine(color: string): NonNullable<LineSeriesOption["markLine"]> {
  return {
    silent: true,
    symbol: "none",
    lineStyle: { color, type: "solid", width: 1 },
    label: { show: false },
    data: [{ yAxis: 0 }],
  };
}

/** A symmetric bound for a correlation axis: at least ±0.5 (the lines stay
 *  readable), at most ±1, else the data's largest |value| rounded up. */
function corrBound(values: (number | null)[]): number {
  const maxAbs = values.reduce((m, v) => (v == null ? m : Math.max(m, Math.abs(v))), 0);
  return Math.min(1, Math.max(0.5, Math.ceil(maxAbs * 10) / 10));
}

const axisLabel = (color: string) => ({ color, fontSize: 9 });

/** The overnight S&P 500 move against the index open gap (keeps
 *  the slider). A US holiday holds no session: the bar is null. */
export function buildOvernightOption(
  axisDates: string[],
  rows: MacroOvernightPassthroughRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50, right: 64 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, { valueFormatter: (v: unknown) => fmtSigned(v) }),
    // The legend's tail stays clear of the right-hand axis name (centered on
    // the axis — its half width at the 9px name font), the Debt charts' pattern.
    legend: { data: [OVERNIGHT_GAP_SERIES, OVERNIGHT_SPX_SERIES], right: 128 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: axisLabel(c.textColor),
    },
    yAxis: [
      {
        type: "value",
        name: "open gap (log %)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: axisLabel(c.textColor),
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "S&P 500 overnight (log %)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: axisLabel(c.textColor),
        splitLine: { show: false },
      },
    ],
    series: [
      {
        type: "bar",
        name: OVERNIGHT_SPX_SERIES,
        yAxisIndex: 1,
        data: rows.map((r) => r.spx_overnight_pct),
        barMaxWidth: 6,
        itemStyle: { color: MUTED_PALETTE[0], opacity: 0.6 },
      } satisfies BarSeriesOption,
      line(OVERNIGHT_GAP_SERIES, rows.map((r) => r.open_gap_pct), {
        lineStyle: { width: 1.6, color: PALETTE_HI },
        itemStyle: { color: PALETTE_HI },
        emphasis: { focus: "series" },
      }),
    ],
  });
}

/** The rolling pass-through gauge of one response over one
 *  window, with its expanding and calendar-year lines. */
export function buildRollingOption(
  axisDates: string[],
  rows: MacroOvernightPassthroughRow[],
  response: PassthroughResponse,
  window: PassthroughWindow,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const meta = PASSTHROUGH_RESPONSES.find((r) => r.id === response) ?? PASSTHROUGH_RESPONSES[0];
  const rollCol = passthroughRollingColumn(response, window);
  const expCol = passthroughExpandingColumn(response);
  const ytdCol = passthroughYtdColumn(response);
  const rollVals = rows.map((r) => r[rollCol] ?? null);
  const expVals = rows.map((r) => r[expCol] ?? null);
  const ytdVals = ytdCol == null ? [] : rows.map((r) => r[ytdCol] ?? null);
  const bound = corrBound([...rollVals, ...expVals, ...ytdVals]);
  const legend = [`${ROLLING_SERIES} (${window})`, EXPANDING_SERIES];
  if (ytdCol != null) legend.push(YTD_SERIES);
  const series: LineSeriesOption[] = [
    {
      ...line(`${ROLLING_SERIES} (${window})`, rollVals, {
        lineStyle: { width: 1.8, color: PALETTE_HI },
        itemStyle: { color: PALETTE_HI },
        emphasis: { focus: "series" },
      }),
      markLine: zeroLine(c.axisLineColor),
    },
    line(EXPANDING_SERIES, expVals, {
      lineStyle: { width: 1.4, type: "dashed", color: MA120_COLOR },
      itemStyle: { color: MA120_COLOR },
    }),
  ];
  if (ytdCol != null) {
    series.push(line(YTD_SERIES, ytdVals, {
      lineStyle: { width: 1.2, type: "dotted", color: MUTED_PALETTE[1] },
      itemStyle: { color: MUTED_PALETTE[1] },
    }));
  }
  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24, right: 64 }),
    tooltip: commonTooltip(mode, { valueFormatter: fmtCorr }),
    legend: { data: legend, right: 64 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: axisLabel(c.textColor),
    },
    yAxis: {
      type: "value",
      name: `${meta.label} corr`,
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: -bound,
      max: bound,
      axisLabel: axisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series,
  });
}

/** Each calendar year's corr of the overnight move with the open
 *  gap and the day return (the last year to date) as bars, the expanding
 *  day-return corr as a line. */
export function buildYearOption(
  rows: MacroOvernightPassthroughRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  // Rows are date-ascending — the last write per year is its last row,
  // i.e. the full-year value (the current year's: its year-to-date).
  const lastOfYear = new Map<string, MacroOvernightPassthroughRow>();
  for (const r of rows) lastOfYear.set(r.date.slice(0, 4), r);
  const years = [...lastOfYear.keys()].sort();
  const finalYear = years[years.length - 1];
  const lastDate = rows[rows.length - 1].date;
  const labels = years.map((y) =>
    (y === finalYear && !lastDate.endsWith("-12-31") ? `${y} YTD` : y));
  const gapVals = years.map((y) => lastOfYear.get(y)?.ytd_corr_gap ?? null);
  const closeVals = years.map((y) => lastOfYear.get(y)?.ytd_corr_close ?? null);
  const expVals = years.map((y) => lastOfYear.get(y)?.exp_corr_close ?? null);
  const bound = corrBound([...gapVals, ...closeVals, ...expVals]);

  const bar = (name: string, data: (number | null)[], color: string): BarSeriesOption => ({
    type: "bar",
    name,
    data,
    barMaxWidth: 22,
    itemStyle: { color, opacity: 0.75 },
    emphasis: { focus: "series" },
  });
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 32, right: 64 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: fmtCorr,
    }),
    legend: { data: [YEAR_GAP_SERIES, YEAR_CLOSE_SERIES, YEAR_EXPANDING_SERIES], right: 64 },
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: axisLabel(c.textColor),
    },
    yAxis: {
      type: "value",
      name: "corr",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: -bound,
      max: bound,
      axisLabel: axisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      {
        ...bar(YEAR_GAP_SERIES, gapVals, PALETTE_HI),
        markLine: zeroLine(c.axisLineColor),
      },
      bar(YEAR_CLOSE_SERIES, closeVals, MUTED_PALETTE[1]),
      {
        type: "line",
        name: YEAR_EXPANDING_SERIES,
        data: expVals,
        showSymbol: true,
        symbolSize: 6,
        connectNulls: true,
        lineStyle: { width: 1.6, type: "dashed", color: MA120_COLOR },
        itemStyle: { color: MA120_COLOR },
        emphasis: { focus: "series" },
      },
    ],
  });
}
