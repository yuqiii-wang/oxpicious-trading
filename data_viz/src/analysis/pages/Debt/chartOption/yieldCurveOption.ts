/**
 * ONE ChinaBond curve's yield + spread options — the series behind a pick
 * of the classification nav's debt mode (GET /api/analysis/debt/yield-curve)
 * in the in-card two-plot layout (time-slider-dev):
 *
 *   buildYieldCurveOption   the curve's yield to maturity — % — the MAIN
 *                           plot: it keeps the commonDataZoom time slider
 *   buildCurveSpreadOption  the curve's spread — bp — the slider-less
 *                           FOOTER plot: a CREDIT spread (curve yield − the
 *                           same-tenor CGB yield) for a credit curve, a
 *                           TERM spread (tenor yield − the 1Y CGB yield) for
 *                           the treasury curve; null where none is published
 *
 * Both plots share the category date axis of the page's rows (the curve's
 * own published sessions).
 */
import type {
  EChartsOption,
  LineSeriesOption,
  XAXisComponentOption,
  YAXisComponentOption,
} from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import {
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtCurveSeriesRow } from "@shared/types";

/** Series names — must match the ui.debt.yield-curves docs seed. */
export const YIELD_SERIES_NAME = "Yield";
export const SPREAD_SERIES_NAME = "Spread";

const YIELD_COLOR = PALETTE_HI;
const SPREAD_COLOR = MUTED_PALETTE[1];

/** % → bp: the spread plot's reading unit (the API's values are %). */
function toBp(v: number | null): number | null {
  return v == null ? null : v * 100;
}

/** Dense daily line — the stacked-panel perf contract: lttb
 *  downsampling + no per-segment hit-testing on a 1.7k-point line. */
function lineSeries(name: string, data: (number | null)[], color: string): LineSeriesOption {
  return {
    type: "line",
    name,
    data,
    showSymbol: false,
    connectNulls: true,
    sampling: "lttb",
    triggerLineEvent: false,
    lineStyle: { color, width: 1.6 },
    itemStyle: { color },
  };
}

function dateAxis(axisDates: string[], mode: ThemeMode): XAXisComponentOption {
  const c = axisColors(mode);
  return {
    type: "category",
    data: axisDates,
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisLabel: { color: c.textColor, fontSize: 9 },
  };
}

function valueAxis(mode: ThemeMode, name: string): YAXisComponentOption {
  const c = axisColors(mode);
  return {
    type: "value",
    name,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    scale: true,
    axisLabel: { color: c.textColor, fontSize: 9 },
    splitLine: { lineStyle: { color: c.splitLineColor } },
  };
}

export function buildYieldCurveOption(
  axisDates: string[],
  rows: DebtCurveSeriesRow[],
  mode: ThemeMode,
): EChartsOption {
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    legend: null,
    tooltip: commonTooltip(mode, { valueFormatter: (v: number) => v.toFixed(3) }),
    xAxis: dateAxis(axisDates, mode),
    yAxis: valueAxis(mode, "Yield (%)"),
    series: [lineSeries(YIELD_SERIES_NAME, rows.map((r) => r.yield_pct), YIELD_COLOR)],
  });
}

/** The footer plot: no slider (the main plot's window reaches it through
 *  the card's zoom broadcast) → a tighter bottom margin. */
export function buildCurveSpreadOption(
  axisDates: string[],
  rows: DebtCurveSeriesRow[],
  mode: ThemeMode,
): EChartsOption {
  return stripZoomSlider(
    baseChartOption(mode, {
      grid: commonGrid({ bottom: 34 }),
      dataZoom: commonDataZoom(),
      legend: null,
      tooltip: commonTooltip(mode, { valueFormatter: (v: number) => v.toFixed(1) }),
      xAxis: dateAxis(axisDates, mode),
      yAxis: valueAxis(mode, "Spread (bp)"),
      series: [lineSeries(SPREAD_SERIES_NAME, rows.map((r) => toBp(r.spread_pct)), SPREAD_COLOR)],
    }),
  );
}
