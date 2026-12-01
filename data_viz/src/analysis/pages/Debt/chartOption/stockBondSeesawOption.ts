/**
 * Stock-bond see-saw options (股债跷跷板) — three builders over one index's
 * analysis.debt_stock_bond_seesaw rows:
 *
 *   buildSeesawPriceOption    the index close (left axis) against the picked
 *                             tenor's CGB yield (right axis) — the page's
 *                             FIRST chart, the only one that keeps the
 *                             commonDataZoom time slider
 *   buildSeesawRollingOption  the rolling correlation / beta, one line per
 *                             tenor, over the picked window — a zero line
 *                             marks the regime flip; no slider of its own
 *                             (the page strips it, the broadcast carries it)
 *   buildSeesawYearOption     the calendar-year correlation (bars) with the
 *                             expanding since-first-row correlation (line)
 *                             — a static bar chart, outside the sync group
 *
 * Positive correlation = the see-saw (stocks up → yields up → bonds down);
 * negative = stocks and bonds rallying together.
 */
import type { BarSeriesOption, EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MA120_COLOR,
  PALETTE_HI,
  SEESAW_TENOR_SERIES,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtSeesawTenor, DebtStockBondSeesawRow } from "@shared/types";
import {
  fmtCorr,
  seesawColumn,
  seesawCumulativeColumn,
  seesawYieldColumn,
  type SeesawMetric,
  type SeesawWindow,
} from "../constants";

/** Series names — must match the ui.debt.stock-bond-seesaw docs seed. */
export const SEESAW_CLOSE_SERIES = "Index close";
export const SEESAW_YIELD_SERIES = "CGB yield";
export const SEESAW_YEAR_SERIES = "Calendar-year corr";
export const SEESAW_EXPANDING_SERIES = "Expanding corr";

const HEADLINE_TENOR = SEESAW_TENOR_SERIES[2];

function tenorOf(tenor: DebtSeesawTenor) {
  return SEESAW_TENOR_SERIES.find((s) => s.tenor === tenor) ?? HEADLINE_TENOR;
}

function indexByDate(rows: DebtStockBondSeesawRow[]): Map<string, DebtStockBondSeesawRow> {
  const byDate = new Map<string, DebtStockBondSeesawRow>();
  for (const r of rows) byDate.set(r.date, r);
  return byDate;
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

/** A nice axis step for a raw spacing (1 / 2 / 2.5 / 5 x 10^k). */
function niceStep(raw: number): number {
  const pow = 10 ** Math.floor(Math.log10(raw));
  const m = raw / pow;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * pow;
}

/** A beta axis that keeps zero in view (a sign flip is the reading), with a
 *  5 % pad, snapped outward to a nice step so the tick labels read clean
 *  (an unsnapped bound prints as e.g. "4.9718212"). */
function signedBounds(values: (number | null)[]): { min: number; max: number } {
  let lo = 0;
  let hi = 0;
  for (const v of values) {
    if (v == null) continue;
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  const span = (hi - lo) || Math.abs(hi) || 1;
  const step = niceStep(span / 5);
  const pad = span * 0.05;
  const snap = (x: number, fn: (v: number) => number): number =>
    Math.round(fn(x / step) * step * 1e9) / 1e9;
  return { min: snap(lo - pad, Math.floor), max: snap(hi + pad, Math.ceil) };
}

const axisLabel = (color: string) => ({ color, fontSize: 9 });
const fmt4 = (v: unknown): string => {
  const n = Number(v);
  return v == null || !Number.isFinite(n) ? "—" : n.toFixed(4);
};

/** Chart 1 — the index against the picked tenor's CGB yield (keeps the slider). */
export function buildSeesawPriceOption(
  axisDates: string[],
  rows: DebtStockBondSeesawRow[],
  tenor: DebtSeesawTenor,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = indexByDate(rows);
  const meta = tenorOf(tenor);
  const yieldCol = seesawYieldColumn(tenor);
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50, right: 64 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, { valueFormatter: fmt4 }),
    // right: 124 keeps the legend clear of the right-hand axis name
    legend: { data: [SEESAW_CLOSE_SERIES, SEESAW_YIELD_SERIES], right: 124 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: axisLabel(c.textColor),
    },
    yAxis: [
      {
        type: "value",
        name: "close",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: axisLabel(c.textColor),
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "yield (%)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: axisLabel(c.textColor),
        splitLine: { show: false },
      },
    ],
    series: [
      line(SEESAW_CLOSE_SERIES, axisDates.map((d) => byDate.get(d)?.close ?? null), {
        lineStyle: { width: 2, color: PALETTE_HI },
        itemStyle: { color: PALETTE_HI },
        emphasis: { focus: "series" },
      }),
      line(SEESAW_YIELD_SERIES, axisDates.map((d) => byDate.get(d)?.[yieldCol] ?? null), {
        yAxisIndex: 1,
        lineStyle: { width: 1.4, type: "dashed", color: meta.color },
        itemStyle: { color: meta.color },
      }),
    ],
  });
}

/** Chart 2 — the rolling see-saw gauge: corr or beta per tenor over the window. */
export function buildSeesawRollingOption(
  axisDates: string[],
  rows: DebtStockBondSeesawRow[],
  window: SeesawWindow,
  metric: SeesawMetric,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = indexByDate(rows);
  const isCorr = metric === "corr";
  const columns = SEESAW_TENOR_SERIES.map((s) =>
    axisDates.map((d) => byDate.get(d)?.[seesawColumn(metric, s.tenor, window)] ?? null));
  const bound = corrBound(columns.flat());
  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24, right: 64 }),
    tooltip: commonTooltip(mode, { valueFormatter: isCorr ? fmtCorr : fmt4 }),
    legend: { data: SEESAW_TENOR_SERIES.map((s) => s.label), right: 64 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: axisLabel(c.textColor),
    },
    yAxis: {
      type: "value",
      name: isCorr ? "corr" : "bp / 1%",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      ...(isCorr ? { min: -bound, max: bound } : signedBounds(columns.flat())),
      axisLabel: axisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: SEESAW_TENOR_SERIES.map((s, i): LineSeriesOption => ({
      ...line(s.label, columns[i], {
        lineStyle: { width: s.tenor === HEADLINE_TENOR.tenor ? 2 : 1.2, color: s.color },
        itemStyle: { color: s.color },
        emphasis: { focus: "series" },
      }),
      // one zero line for the panel, riding its first series
      ...(i === 0 ? { markLine: zeroLine(c.axisLineColor) } : {}),
    })),
  });
}

/** Chart 3 — each calendar year's correlation (the last year to date) as
 *  bars, the expanding since-first-row correlation as a line. */
export function buildSeesawYearOption(
  rows: DebtStockBondSeesawRow[],
  tenor: DebtSeesawTenor,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const meta = tenorOf(tenor);
  // Rows are date-ascending — the last write per year is its last row,
  // i.e. the full-year value (the current year's: its year-to-date).
  const lastOfYear = new Map<string, DebtStockBondSeesawRow>();
  for (const r of rows) lastOfYear.set(r.date.slice(0, 4), r);
  const years = [...lastOfYear.keys()].sort();
  const finalYear = years[years.length - 1];
  const lastDate = rows[rows.length - 1].date;
  const labels = years.map((y) =>
    (y === finalYear && !lastDate.endsWith("-12-31") ? `${y} YTD` : y));
  const ytdCol = seesawCumulativeColumn("ytd_corr", tenor);
  const expCol = seesawCumulativeColumn("exp_corr", tenor);
  const yearVals = years.map((y) => lastOfYear.get(y)?.[ytdCol] ?? null);
  const expVals = years.map((y) => lastOfYear.get(y)?.[expCol] ?? null);
  const bound = corrBound([...yearVals, ...expVals]);

  const bars: BarSeriesOption = {
    type: "bar",
    name: SEESAW_YEAR_SERIES,
    data: yearVals,
    barMaxWidth: 36,
    itemStyle: { color: meta.color, opacity: 0.7 },
    emphasis: { focus: "series" },
    markLine: zeroLine(c.axisLineColor),
  };
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 32, right: 64 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: fmtCorr,
    }),
    legend: { data: [SEESAW_YEAR_SERIES, SEESAW_EXPANDING_SERIES], right: 64 },
    xAxis: {
      type: "category",
      data: labels,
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
    series: [
      bars,
      {
        type: "line",
        name: SEESAW_EXPANDING_SERIES,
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
